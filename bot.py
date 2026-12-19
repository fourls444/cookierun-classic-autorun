import json
import random
import time
from pathlib import Path
from subprocess import CalledProcessError, TimeoutExpired

from adb import (DeviceOffline, device_capture_screen, device_connect, device_reset_app, device_tap,
                 is_device_failure, reconnect_android, set_device, wait_for_android_boot)
from ldplayer import find_instance, resize_player, restart_instance
from actions import (
    BoostDisconnected,
    accept_congratulations,
    accept_daily_checkin,
    accept_daily_checkin_boost_set,
    accept_daily_new,
    accept_daily_treasure,
    accept_enter_league,
    accept_league_results,
    accept_level_up,
    accept_mystery_box,
    accept_overtake_break_score,
    accept_previous_rank_results,
    accept_relic_claim,
    accept_too_many_treasures,
    close_announcement_dialog,
    complete_finish,
    handle_anti_bot,
    handle_inactive,
    handle_quick_receive_and_send_lives,
    handle_send_friend_life,
    friends_tab_visible,
    open_relic_complete,
    play_game,
    purchase_cookie_relay,
    purchase_desired_random_boost,
    purchase_fast_start,
    selected_boosts,
    start_game,
    using_cookie_relay,
    using_fast_start,
)
from config import (
    BOOST_17P_BASE_SPEED_TEMPLATE,
    BOOST_15P_SCORE_BONUS_TEMPLATE,
    BOOST_20P_HP_FROM_POTIONS_TEMPLATE,
    BOOST_2PIT_LIFTS_TEMPLATE,
    BOOST_70P_CRUSH_CHANCE_TEMPLATE,
    BOOST_DOUBLE_COINS_TEMPLATE,
    BOOST_GOLD_COIN_MAGIC_TEMPLATE,
    BOOST_M15P_HP_DRAIN_TEMPLATE,
    BOOST_M30P_COLLISION_DAMAGE_TEMPLATE,
    BOOST_MAGNETIC_AURA_TEMPLATE,
    BOOST_REVIVE_ONCE_WITH_80HP_TEMPLATE,
    CONNECTION_LOST_RELOAD_BUTTON,
    DETECTION_ALWAYS_STAGES,
    DETECTION_GROUPS,
    DETECTION_RECOVERY_SCAN_INTERVAL,
    DEVICE_IP,
    DEVICE_PORT,
    FRIENDS_TAB_BUTTON,
    SESSION_RESET_INTERVAL,
    LIVES_INTERVAL,
    UI_NEXT_ROUND_DELAY,
    UI_NEXT_ROUND_DELAY_MIN,
)
from detection import detect_stage, detect_templates, load_templates
from run_statistics import RunStatistics, write_json
from box_results import ResultConnectionLost, read_result_screen
from box_types import mystery_box_rewards_visible, read_box_types
from startup_updates import (GAME_ACTIVITY, GAME_PACKAGE, StartupUpdates, adb_command, foreground_package, loading_progress,
                             verification_required)
from opening_jumps import OpeningJumps, gameplay_controls_visible
from gift_draw import draw_gifts, gift_control, gift_draw_screen, gift_main_menu, wait_for_screen
from screen_text import keep_successful_screenshots, save_evidence

# -------------------
# BOT OPTIONS
# -------------------
BOOST_CHOICES = [
    ("Double Coins",            BOOST_DOUBLE_COINS_TEMPLATE),
    ("+15% Score Bonus",        BOOST_15P_SCORE_BONUS_TEMPLATE),
    ("-15% HP Drain",           BOOST_M15P_HP_DRAIN_TEMPLATE),
    ("Revive Once with 80 HP",  BOOST_REVIVE_ONCE_WITH_80HP_TEMPLATE),
    ("70% Crush Chance",        BOOST_70P_CRUSH_CHANCE_TEMPLATE),
    ("+17% Base Speed",         BOOST_17P_BASE_SPEED_TEMPLATE),
    ("Gold Coin Magic",         BOOST_GOLD_COIN_MAGIC_TEMPLATE),
    ("-30% Collision Damage",   BOOST_M30P_COLLISION_DAMAGE_TEMPLATE),
    ("+20% HP from Potions",    BOOST_20P_HP_FROM_POTIONS_TEMPLATE),
    ("Magnetic Aura",           BOOST_MAGNETIC_AURA_TEMPLATE),
    ("2 Pit Lifts",             BOOST_2PIT_LIFTS_TEMPLATE),
]
SETTINGS_PATH = Path(__file__).with_name('last_settings.json')


def save_options(path, options):
    write_json(path, {key: value for key, value in options.items()
                      if key not in ('desired_boost_template', 'run_mode')})


def get_detection_stage_names(group_name, exclude=None):
    stage_names = []
    # For non-in-game groups, always stages have higher priority
    if group_name != "IN_GAME":
        for stage_name in DETECTION_ALWAYS_STAGES:
            if stage_name not in stage_names:
                stage_names.append(stage_name)
    # Add stages from the specified detection group
    for stage_name in DETECTION_GROUPS[group_name]:
        if stage_name not in stage_names:
            stage_names.append(stage_name)
    # For in-game, always stages are appended last (original behavior)
    if group_name == "IN_GAME":
        for stage_name in DETECTION_ALWAYS_STAGES:
            if stage_name not in stage_names:
                stage_names.append(stage_name)
    if exclude:
        stage_names = [s for s in stage_names if s not in exclude]
    return stage_names


def load_saved_options(path):
    try:
        saved = json.loads(path.read_text(encoding='utf-8'))
        flags = ('use_fast_start', 'use_cookie_relay',
                 'use_desired_random_boost', 'detect_relic')
        if not isinstance(saved, dict) or any(type(saved.get(key)) is not bool for key in flags):
            raise ValueError('Invalid saved options')
        options = {key: saved[key] for key in flags}
        options['jump_at_start'] = saved.get('jump_at_start') is True
        options['keep_success_screenshots'] = saved.get('keep_success_screenshots') is True
        gift_limit = saved.get('gift_limit', 1)
        options['gift_limit'] = gift_limit if type(gift_limit) is int and 1 <= gift_limit <= 9999 else 1
        round_limit = saved.get('round_limit', 0)
        options['round_limit'] = round_limit if type(round_limit) is int and round_limit >= 0 else 0
        device_port = saved.get('device_port', DEVICE_PORT)
        options['device_port'] = device_port if type(device_port) is int and 0 < device_port < 65536 else DEVICE_PORT
        boost_name = saved.get('desired_boost_name') if options['use_desired_random_boost'] else None
        choices = dict(BOOST_CHOICES)
        if options['use_desired_random_boost'] and (
            not isinstance(boost_name, str) or boost_name not in choices
        ):
            raise ValueError('Unknown saved boost')
        options['desired_boost_name'] = boost_name
        options['desired_boost_template'] = choices.get(boost_name)
        return options
    except FileNotFoundError:
        return None
    except (OSError, ValueError):
        print('Saved settings could not be read. Please choose your settings again.')
        return None


def prompt_user_options(settings_path=None):
    path = Path(settings_path) if settings_path is not None else SETTINGS_PATH
    saved = load_saved_options(path)
    if saved is not None:
        print('Last saved settings')
        for label, key in [('Fast Start', 'use_fast_start'), ('Cookie Relay', 'use_cookie_relay')]:
            print(f'{label}: {"On" if saved[key] else "Off"}')
        print(f'Random Boost: {saved["desired_boost_name"] or "Off"}')
        print(f'Claim Relics: {"On" if saved["detect_relic"] else "Off"}')
        while True:
            choice = input('Use these settings? [y/n]: ').strip().lower()
            if choice in ('', 'y', 'yes'):
                return saved
            if choice in ('n', 'no'):
                break
            print('Please enter Y or N.')

    desired_boost_template = None
    desired_boost_name = None

    print("⚙️ --- Bot Options ---")
    use_fast_start = input("⚡ Use Fast Start (buy + use)? [y/n]: ").strip().lower() == "y"
    use_cookie_relay = input("🍪 Use Cookie Relay (buy + use)? [y/n]: ").strip().lower() == "y"
    use_desired_random_boost = input("🎲 Use Desired Random Boost (buy + use)? [y/n]: ").strip().lower() == "y"
    if use_desired_random_boost:
        print("  Select desired boost (must match the boost option configured in-game):")
        for i, (name, _) in enumerate(BOOST_CHOICES, 1):
            print(f"  {i:2}. {name}")
        while True:
            choice = input("  Enter number: ").strip()
            if choice.isdigit() and 1 <= int(choice) <= len(BOOST_CHOICES):
                desired_boost_template = BOOST_CHOICES[int(choice) - 1][1]
                desired_boost_name = BOOST_CHOICES[int(choice) - 1][0]
                print(f"  ✅ Selected: {desired_boost_name}")
                break
            print(f"  ⚠️ Please enter a number between 1 and {len(BOOST_CHOICES)}.")
    detect_relic = input("🏺 Detect Relic (open + claim)? [y/n]: ").strip().lower() == "y"
    port_input = input(f"📱 LDPlayer ADB port for LDMultiplayer instances [{DEVICE_PORT}]: ").strip()
    if port_input.isascii() and port_input.isdecimal() and 0 < int(port_input) < 65536:
        device_port = int(port_input)
    else:
        device_port = DEVICE_PORT
    print("---------------------")

    options = {
        "use_fast_start": use_fast_start,
        "use_cookie_relay": use_cookie_relay,
        "use_desired_random_boost": use_desired_random_boost,
        "desired_boost_template": desired_boost_template,
        "desired_boost_name": desired_boost_name if use_desired_random_boost else None,
        "detect_relic": detect_relic,
        "jump_at_start": False,
        "round_limit": 0,
        "device_port": device_port,
    }
    try:
        save_options(path, options)
    except OSError:
        print('Could not save settings. Using your selections for this session.')
    return options


# -------------------
# MAIN LOOP
# -------------------
def recover_game_connection(wait, on_status, updates, *, resume_round=False, resume_purchase=False):
    max_attempts = 2
    rank_screens = {
        'ENTER_LEAGUE': accept_enter_league,
        'PREVIOUS_RANK_RESULTS': accept_previous_rank_results,
        'LEAGUE_RESULTS': accept_league_results,
    }
    round_screens = ('GAME_COMPLETE', 'MYSTERY_BOX', 'OVERTAKE_BREAK_SCORE')
    stages = ['ANTI_BOT', 'CONNECTION_LOST', *rank_screens,
              *(round_screens if resume_round else ()), *(['PURCHASE_ITEM'] if resume_purchase else []), 'MAINMENU']
    last_rank_screen = None
    for attempt in range(1, max_attempts + 1):
        if on_status:
            on_status(f'Reconnecting: {attempt}/{max_attempts}')
        print(f'🔌 Connection lost. Tapping Confirm ({attempt}/{max_attempts}).')
        device_tap(*CONNECTION_LOST_RELOAD_BUTTON)

        loading = False
        previous_results = False
        known_transition = False
        extra_checks = 0
        check = 0
        while check < 15 + extra_checks:
            check += 1
            wait(2)
            screen = device_capture_screen()
            stage = detect_stage(screen, stages)
            if stage == 'ANTI_BOT':
                raise verification_required(screen)
            if stage == 'CONNECTION_LOST':
                continue
            if detect_templates(screen, ('PREVIOUS_RESULTS_NOTICE.png',), (450, 200, 830, 290)):
                known_transition = False
                if not previous_results and detect_templates(
                        screen, ('PREVIOUS_RESULTS_CONFIRM.png',), (485, 395, 785, 505)):
                    print('Previous Results Found')
                    device_tap(635, 452)
                    previous_results = True
                    extra_checks = max(25, check - 5)
                continue
            if detect_templates(screen, ('RECONNECT_LOADING.png',), (500, 425, 785, 565)):
                known_transition = True
                if not loading:
                    loading = True
                    extra_checks = 25
                    print('Waiting for Game to Load')
                    if on_status:
                        on_status('Waiting for Game to Load')
                continue
            known_transition = False
            if stage in rank_screens:
                if stage != last_rank_screen:
                    print(f'🏆 Reconnect: Detected Stage: {stage}')
                    rank_screens[stage]()
                last_rank_screen = stage
                continue
            last_rank_screen = None
            if stage in round_screens:
                print(f'✅ Connection restored at {stage}. Resuming results.')
                if on_status:
                    on_status('Resuming results')
                return 'POST_GAME'
            if updates.dismiss_popup(screen):
                continue
            if stage == 'PURCHASE_ITEM' and resume_purchase:
                print('✅ Connection restored. Back at item selection.')
                return 'PRE_GAME'
            if stage == 'MAINMENU':
                print('✅ Connection restored. Back at the main menu.')
                if on_status:
                    on_status('Connection restored')
                return 'PRE_GAME'
            if check % 5 == 0 and updates.check_login_during_reconnect(screen):
                return 'PRE_GAME'

        if stage != 'CONNECTION_LOST':
            break

    if stage == 'CONNECTION_LOST' or known_transition:
        raise RuntimeError('Connection lost. The game did not return to the main menu or a recognized result screen. Check LDPlayer, then start again.')
    try:
        evidence = save_evidence(screen, 'reconnect-screen', error=True)
        print(f'📸 Reconnect screenshot saved: {evidence}')
    except (OSError, ValueError, RuntimeError) as error:
        print(f'⚠️ Reconnect screenshot unavailable: {error}')
    raise RuntimeError('Connection lost. The game did not return to the main menu or a recognized result screen. Check LDPlayer, then start again.')



def wait_for_item_selection(wait, updates, *, on_status=None):
    """Confirm that the main menu's Play button takes us to item selection."""
    popup_actions = {
        'ENTER_LEAGUE': accept_enter_league,
        'CONGRATULATIONS': accept_congratulations,
        'LEVEL_UP': accept_level_up,
        'DAILY_CHECKIN_BOOST_SET': accept_daily_checkin_boost_set,
        'DAILY_CHECKIN': accept_daily_checkin,
        'DAILY_TREASURE': accept_daily_treasure,
        'DAILY_NEW': accept_daily_new,
    }
    stages = ['ANTI_BOT', 'CONNECTION_LOST', *popup_actions, 'PURCHASE_ITEM', 'MAINMENU']
    popup_attempts = 0
    returning_from_popup = False
    deadline = time.monotonic() + 15
    next_tap_at = 0.0
    max_retries = 3
    attempts = 0
    screen = None
    if on_status:
        on_status('Opening Item Selection')
    while time.monotonic() < deadline:
        screen = device_capture_screen()
        stage = detect_stage(screen, stages)
        if stage == 'ANTI_BOT':
            raise verification_required(screen)
        if stage == 'CONNECTION_LOST':
            return screen, stage
        dismissed = updates.dismiss_popup(screen)
        if dismissed:
            wait(0.6)
        elif stage in popup_actions:
            if popup_attempts >= 6:
                break
            popup_attempts += 1
            print(f'Detected Stage: {stage}')
            popup_actions[stage]()
            dismissed = True
        if dismissed:
            # Allow a fresh frame even if the popup appeared just before timeout.
            returning_from_popup = True
            deadline = max(deadline, time.monotonic() + 3)
            continue
        if stage == 'PURCHASE_ITEM':
            return screen, stage
        if returning_from_popup and stage == 'MAINMENU':
            deadline = time.monotonic() + 15
            returning_from_popup = False
        if attempts <= max_retries and time.monotonic() >= next_tap_at:
            position = gift_control(screen, 'HOME_PLAY', enabled=True)
            if position is not None and (stage == 'MAINMENU' or gift_control(screen, 'HOME_RIBBON')):
                attempts += 1
                if attempts > 1:
                    print(f'Main Menu Play Retry: {attempts - 1}/{max_retries}')
                start_game(position)
                next_tap_at = time.monotonic() + 2
                deadline = max(deadline, next_tap_at + 1)
        wait(0.25)

    message = 'Item Selection Not Confirmed.'
    if screen is not None:
        try:
            path = save_evidence(screen, 'item-selection-not-confirmed', error=True)
            message += f' Screenshot: {path}'
        except (OSError, RuntimeError, ValueError):
            pass
    raise RuntimeError(message)


def wait_for_play_start(wait, updates, *, on_status=None):
    """Retry Play only on item selection and return the frame that confirms the transition."""
    deadline = time.monotonic() + 18
    next_tap_at = 0.0
    attempts = 0
    screen = None
    if on_status:
        on_status('Waiting for Game to Start')
    while time.monotonic() < deadline:
        screen = device_capture_screen()
        stage = detect_stage(screen, ['ANTI_BOT', 'CONNECTION_LOST', 'GAME_START',
                                      'GAME_RELAY', 'GAME_COMPLETE', 'PURCHASE_ITEM'])
        if stage == 'ANTI_BOT':
            raise verification_required(screen)
        if stage in ('CONNECTION_LOST', 'GAME_START', 'GAME_RELAY', 'GAME_COMPLETE'):
            return screen, stage
        if updates.dismiss_popup(screen):
            wait(0.6)
            continue
        if stage == 'PURCHASE_ITEM':
            if attempts < 3 and time.monotonic() >= next_tap_at and selected_boosts(screen) is None:
                attempts += 1
                if attempts > 1:
                    print(f'Item Selection Play Retry: {attempts - 1}/2')
                play_game()
                next_tap_at = time.monotonic() + 2
        elif gameplay_controls_visible(screen):
            return screen, None
        wait(0.25)

    message = 'Game Start Not Confirmed.'
    if screen is not None:
        try:
            path = save_evidence(screen, 'game-start-not-confirmed', error=True)
            message += f' Screenshot: {path}'
        except (OSError, RuntimeError, ValueError):
            pass
    raise RuntimeError(message)


class FrozenGame(RuntimeError):
    """The same game frame persisted for a full minute."""


def restart_game(wait, on_status):
    wait(0)
    if on_status:
        on_status('Restarting Cookie Run')
    print('[WAIT] Restarting Cookie Run')
    adb_command('am', 'force-stop', GAME_PACKAGE)
    wait(0)
    # A cold launch can outlast adb's timeout even after Android accepts it.
    adb_command('am', 'start', '-n', GAME_ACTIVITY)
    for _ in range(30):
        wait(1)
        if foreground_package() == GAME_PACKAGE:
            print('[OK] Cookie Run Restarted')
            return
    raise RuntimeError('Cookie Run Restart Failed')


class AutoRecovery:
    """Count restarts across failures until a new round actually finishes."""

    def __init__(self, port):
        self.port = port
        self.completed = None
        self.restarts = 0
        self.game_restarts = 0

    def recover(self, completed, wait, on_status):
        if completed != self.completed:
            self.completed = completed
            self.restarts = 0
            self.game_restarts = 0
        wait(0)
        if on_status:
            on_status('Checking ADB')
        try:
            reconnect_android(wait)
        except DeviceOffline:
            self.restart_player(wait, on_status)
            return
        if self.game_restarts >= 2:
            raise RuntimeError('Game Recovery Failed Before Next Round Completed')
        while self.game_restarts < 2:
            self.game_restarts += 1
            try:
                restart_game(wait, on_status)
                return
            except (RuntimeError, TimeoutExpired) as error:
                if self.game_restarts >= 2:
                    raise
                print(f'[WARN] Game Launch Failed: {error}')
                wait(3)
                try:
                    reconnect_android(wait)
                except DeviceOffline:
                    self.restart_player(wait, on_status)
                    return

    def restart_player(self, wait, on_status):
        if self.restarts >= 2:
            raise RuntimeError('LDPlayer Restart Limit Reached')
        console, index = find_instance(self.port)
        while self.restarts < 2:
            self.restarts += 1
            status = f'Restarting LDPlayer {index}: {self.restarts}/2'
            print(f'[WAIT] {status}')
            if on_status:
                on_status(status)
            try:
                restart_instance(console, index, wait)
                if on_status:
                    on_status('Waiting for Android')
                if not wait_for_android_boot(wait):
                    print('[WARN] Android Boot Timed Out')
                    continue
                print('[OK] Android Ready')
                restart_game(wait, on_status)
                if not resize_player(console, index, wait):
                    print('[WARN] LDPlayer Resize Skipped')
                self.game_restarts = 1
                return
            except (CalledProcessError, TimeoutExpired, RuntimeError) as error:
                print(f'[WARN] LDPlayer Recovery Failed: {error}')
        raise RuntimeError('LDPlayer Restart Limit Reached')


def main(options=None, *, stop=None, on_status=None, statistics_factory=None, on_error=None, on_reward=None):
    statistics = None
    interactive_window = stop is not None

    def wait(seconds):
        if stop is None:
            time.sleep(seconds)
        elif stop.wait(seconds):
            raise KeyboardInterrupt

    def run_loop(*, recovering):
        nonlocal last_lives_time
        updates = StartupUpdates()
        relic_exclude = None if options["detect_relic"] else {"RELIC_COMPLETE", "RELIC_CLAIM"}

        last_stage = None
        is_first_game = True
        detection_group = "PRE_GAME"
        last_detected_time = time.time()
        session_start_time = time.time()
        session_reset_interval = random.uniform(*SESSION_RESET_INTERVAL)
        lives_interval = LIVES_INTERVAL
        pending_send_friend_life = False
        opening_jumps = None
        skip_recovered_result = recovering and statistics.current is None
        startup_deadline = time.monotonic() + 120 if recovering else None
        best_progress = -1
        loading_limit = time.monotonic() + 360
        previous_results_tapped = False
        previous_frame = None
        last_change = time.monotonic()
        play_start = None
        interrupted_boost = None

        while stop is None or not stop.is_set():
            if play_start is None:
                device_screen = device_capture_screen()
                confirmed_stage = None
            else:
                device_screen, confirmed_stage = play_start
                play_start = None
            if interactive_window and detect_stage(device_screen, ['ANTI_BOT']):
                raise verification_required(device_screen)
            if recovering and startup_deadline is not None:
                progress = loading_progress(device_screen)
                if progress is not None:
                    if best_progress < 0 or progress >= best_progress + 12:
                        best_progress = progress
                        startup_deadline = min(loading_limit, time.monotonic() + 120)
                        print('[WAIT] Loading Game')
                        if on_status:
                            on_status('Waiting for Game to Load')
                    if time.monotonic() < startup_deadline:
                        wait(2)
                        continue
                elif best_progress >= 0:
                    best_progress = -1
                    startup_deadline = min(loading_limit, time.monotonic() + 120)
            if startup_deadline is not None and time.monotonic() >= startup_deadline:
                if (recovering and recovery.game_restarts < 2 and not updates.login_required
                        and (progress is not None or foreground_package() in
                             ('com.ldmnq.launcher3', 'com.android.launcher3'))):
                    print('[WARN] Game Restart Timed Out: Retrying')
                    raise FrozenGame('Game Restart Timed Out')
                message = 'Game Restart Timed Out'
                try:
                    path = save_evidence(device_screen, 'game-restart-timeout', error=True)
                    message += f'. Screenshot: {path}'
                except (OSError, RuntimeError, ValueError):
                    pass
                raise RuntimeError(message)
            if mode == 'auto' and is_first_game and detection_group == 'PRE_GAME':
                # A dimmed relic badge can match behind the previous-results dialog.
                if detect_templates(device_screen, ('PREVIOUS_RESULTS_NOTICE.png',), (450, 200, 830, 290)):
                    if startup_deadline is None:
                        startup_deadline = time.monotonic() + 120
                    if not previous_results_tapped and detect_templates(
                            device_screen, ('PREVIOUS_RESULTS_CONFIRM.png',), (485, 395, 785, 505)):
                        print('Previous Results Found')
                        device_tap(635, 452)
                        previous_results_tapped = True
                        skip_recovered_result = statistics.current is None
                    wait(1)
                    continue
                if startup_deadline is not None:
                    confirmed_stage = detect_stage(device_screen, ['CONNECTION_LOST', 'GAME_COMPLETE',
                                                                    'MYSTERY_BOX', 'OVERTAKE_BREAK_SCORE'])
            if detection_group == 'IN_GAME' and interactive_window:
                sample = device_screen[::8, ::8].tobytes()
                if sample != previous_frame:
                    previous_frame = sample
                    last_change = time.monotonic()
                elif time.monotonic() - last_change >= 60 and foreground_package() == GAME_PACKAGE:
                    raise FrozenGame('Game Screen Frozen')
            else:
                previous_frame = None
            if detection_group != 'IN_GAME' and updates.dismiss_popup(device_screen):
                if startup_deadline is not None:
                    startup_deadline = time.monotonic() + 120
                last_stage = None
                wait(1)
                continue
            stage = confirmed_stage or detect_stage(
                device_screen, get_detection_stage_names(detection_group, exclude=relic_exclude))
            if mode != 'auto' and stage not in ('CONNECTION_LOST', 'ENTER_LEAGUE'):
                if mode == 'gifts' and gift_draw_screen(device_screen):
                    stage = 'GIFT_DRAW'
                elif mode == 'hearts' and friends_tab_visible(device_screen):
                    stage = 'MAINMENU'
                elif gift_main_menu(device_screen):
                    stage = 'MAINMENU'
            if startup_deadline is not None and (stage == 'MAINMENU' or updates.login_required):
                startup_deadline = None
            if updates.login_required:
                if stage != 'MAINMENU':
                    wait(2)
                    continue
                updates.login_required = False
            if stage is None:
                if time.time() - last_detected_time >= DETECTION_RECOVERY_SCAN_INTERVAL[detection_group]:
                    stage = detect_stage(device_screen, exclude=relic_exclude)
                    last_detected_time = time.time()
            else:
                last_detected_time = time.time()

            if stage in ('MAINMENU', 'GAME_RELAY', 'GAME_COMPLETE', 'CONNECTION_LOST'):
                opening_jumps = None
            if stage is None and opening_jumps is not None:
                if opening_jumps.observe(device_screen, wait):
                    opening_jumps = None
                wait(0.20)
                continue

            if stage is None and updates.handle_if_needed(device_screen):
                if startup_deadline is not None:
                    startup_deadline = time.monotonic() + 120
                if updates.login_required and on_status:
                    on_status('กรุณา Login')
                last_stage = None
                detection_group = 'PRE_GAME'
                continue

            if mode != 'auto' and stage not in ('MAINMENU', 'GIFT_DRAW', 'CONNECTION_LOST'):
                if last_stage != 'waiting-for-menu' and on_status:
                    on_status('Waiting for Main Menu')
                last_stage = 'waiting-for-menu'
                wait(1)
                continue

            if stage == last_stage:
                wait(0.1)
                continue

            last_stage = stage
            if on_status and stage:
                on_status(stage.replace('_', ' ').title())

            if stage in ("MAINMENU", "GIFT_DRAW"):
                updates.popup_closes = 0
                if mode == 'gifts':
                    if on_status:
                        on_status('Opening Gifts')
                    draw_gifts(wait, device_screen, on_reward=on_reward, dismiss_popup=updates.dismiss_popup)
                    return 'Gift Draw Finished'
                if mode == 'hearts':
                    if on_status:
                        on_status('Sending Hearts')
                    if detect_stage(device_screen, ['MAINMENU']) != 'MAINMENU':
                        device_tap(*FRIENDS_TAB_BUTTON)
                        device_screen = wait_for_screen(
                            wait, lambda frame: frame if detect_stage(frame, ['MAINMENU']) else None,
                            'the Friends tab', activity='Send Hearts', interval=0.1)

                    completed = handle_send_friend_life(
                        on_progress=on_reward, until_exhausted=True, wait=wait, initial_screen=device_screen)
                    if not completed:
                        raise RuntimeError('Heart sending could not continue. Check LDPlayer and the Activity Log.')
                    wait_for_screen(wait, lambda screen: True if (
                        detect_stage(screen, ['MAINMENU']) == 'MAINMENU' or gift_main_menu(screen)
                    ) else None, 'the main menu', activity='Send Hearts')
                    return 'Heart Sending Complete'
                statistics.leave_round()
                skip_recovered_result = False
                if round_limit and statistics.session['summary']['completed'] >= round_limit:
                    print(f'Round limit reached: {round_limit} completed. Stopping at the main menu.')
                    return f'Stopped · Round limit reached ({round_limit})'
                print("🎮 Detected Stage: MAINMENU")
                # Wait screen refresh
                print("⏳ Waiting 5 seconds for screen refresh...")
                wait(5)
                if pending_send_friend_life:
                    print("💌 Sending friend lives after app reset...")
                    handle_send_friend_life()
                    pending_send_friend_life = False
                    last_lives_time = time.time()
                    last_stage = None
                    continue
                elapsed = time.time() - session_start_time
                if not interactive_window and elapsed >= session_reset_interval:
                    print(f"🔄 Session reset triggered after {elapsed / 3600:.2f}h — restarting app...")
                    device_reset_app(
                                     startup_handler=lambda: updates.handle_if_needed(force=True))
                    wait(5)
                    close_announcement_dialog()
                    pending_send_friend_life = time.time() - last_lives_time >= lives_interval
                    session_start_time = time.time()
                    session_reset_interval = random.uniform(*SESSION_RESET_INTERVAL)
                    detection_group = "PRE_GAME"
                    last_stage = None
                    is_first_game = True
                    continue
                lives_elapsed = time.time() - last_lives_time
                if lives_elapsed >= lives_interval:
                    print(f"💌 Heart interval reached ({lives_elapsed / 60:.1f} min) — receiving and sending lives...")
                    handle_quick_receive_and_send_lives()
                    last_lives_time = time.time()
                    last_stage = None
                    continue
                # The MAINMENU pass that follows a round used to restart the loop
                # here, which waited for the screen refresh a second time.
                if detection_group == "POST_GAME":
                    detection_group = "PRE_GAME"
                if not is_first_game:
                    delay = random.uniform(UI_NEXT_ROUND_DELAY_MIN, UI_NEXT_ROUND_DELAY)
                    print(f"⏳ Waiting for {delay:.2f} seconds before starting the next game...")
                    if on_status:
                        on_status('Waiting for next round')
                    wait(delay)
                is_first_game = False
                play_start = wait_for_item_selection(wait, updates, on_status=on_status)
                last_stage = None
                detection_group = "PRE_GAME"
            elif stage == "PURCHASE_ITEM":
                print("🛒 Detected Stage: PURCHASE_ITEM")
                if interrupted_boost is None and options["use_fast_start"]:
                    purchase_fast_start()
                if interrupted_boost is None and options["use_cookie_relay"]:
                    purchase_cookie_relay()
                if options["use_desired_random_boost"]:
                    try:
                        purchase_desired_random_boost(
                            options["desired_boost_template"], options["desired_boost_name"], wait=wait,
                            dismiss_popup=updates.dismiss_popup, boost_choices=BOOST_CHOICES,
                            verify_only=interrupted_boost is True)
                    except BoostDisconnected as error:
                        if not interactive_window or interrupted_boost is not None:
                            raise
                        interrupted_boost = error.submitted
                        print('[WARN] Boost Interrupted: Connection Lost')
                        detection_group = recover_game_connection(wait, on_status, updates, resume_purchase=True)
                        last_stage = None
                        continue
                    interrupted_boost = None
                play_start = wait_for_play_start(wait, updates, on_status=on_status)
                _, started_stage = play_start
                if started_stage != 'CONNECTION_LOST':
                    statistics.begin()
                    if on_status and started_stage is None:
                        on_status('Playing')
                    if (interactive_window and options.get('jump_at_start')
                            and started_stage in (None, 'GAME_START')):
                        fast_start_pending = options['use_fast_start'] and started_stage == 'GAME_START'
                        opening_jumps = OpeningJumps(time.monotonic() + 18, fast_start_pending)
                    detection_group = "IN_GAME"
                last_stage = None
            elif stage == "GAME_START":
                statistics.begin()
                if not interactive_window:
                    print("🏁 Detected Stage: GAME_START")
                if options["use_fast_start"]:
                    using_fast_start()
                    if opening_jumps is not None:
                        opening_jumps.activated = True
                        print('Opening jumps: waiting for Fast Start to finish.')
                detection_group = "IN_GAME"
            elif stage == "GAME_RELAY":
                print("🔄 Detected Stage: GAME_RELAY")
                if options["use_cookie_relay"]:
                    using_cookie_relay()
                detection_group = "IN_GAME"
            elif stage == "GAME_COMPLETE":
                print("✅ Detected Stage: GAME_COMPLETE")
                try:
                    if not skip_recovered_result:
                        capture_round_result(statistics, device_screen, wait)
                except ResultConnectionLost:
                    print('⚠️ Result read interrupted: Connection lost.')
                    detection_group = "POST_GAME"
                    last_stage = None
                    continue
                except TimeoutExpired:
                    print('⚠️ Result read interrupted: Screen capture timed out.')
                    raise
                confirm = detect_templates(device_screen, ('PREVIOUS_RESULTS_CONFIRM.png',), (460, 555, 820, 720))
                if confirm:
                    x, y, width, height = confirm[0]
                    device_tap(x + width // 2, y + height // 2)
                    wait(0.5)
                else:
                    complete_finish()
                detection_group = "POST_GAME"
            elif stage == "MYSTERY_BOX":
                print("🎁 Detected Stage: MYSTERY_BOX")
                try:
                    if not mystery_box_rewards_visible(device_screen):
                        capture_box_types(statistics)
                except ResultConnectionLost:
                    print('⚠️ Mystery Box read interrupted: Connection lost.')
                    detection_group = "POST_GAME"
                    last_stage = None
                    continue
                except TimeoutExpired:
                    print('⚠️ Mystery Box read interrupted: Screen capture timed out.')
                    raise
                accept_mystery_box()
                wait(1.5)
                detection_group = "POST_GAME"
                last_stage = None
            elif stage == "CONGRATULATIONS":
                print("🎉 Detected Stage: CONGRATULATIONS")
                accept_congratulations()
                detection_group = "POST_GAME"
                last_stage = None
            elif stage == "LEVEL_UP":
                print("⬆️ Detected Stage: LEVEL_UP")
                accept_level_up()
                detection_group = "PRE_GAME"
            elif stage == "DAILY_CHECKIN":
                print("📅 Detected Stage: DAILY_CHECKIN")
                accept_daily_checkin()
                detection_group = "PRE_GAME"
            elif stage == "DAILY_CHECKIN_BOOST_SET":
                print("📅 Detected Stage: DAILY_CHECKIN_BOOST_SET")
                accept_daily_checkin_boost_set()
                detection_group = "PRE_GAME"
            elif stage == "DAILY_TREASURE":
                print("💎 Detected Stage: DAILY_TREASURE")
                accept_daily_treasure()
                detection_group = "PRE_GAME"
            elif stage == "DAILY_NEW":
                print("📰 Detected Stage: DAILY_NEW")
                accept_daily_new()
                detection_group = "PRE_GAME"
            elif stage == "ENTER_LEAGUE":
                print("🏆 Detected Stage: ENTER_LEAGUE")
                accept_enter_league()
                detection_group = "PRE_GAME"
            elif stage == "LEAGUE_RESULTS":
                print("🏆 Detected Stage: LEAGUE_RESULTS")
                accept_league_results()
                detection_group = "PRE_GAME"
            elif stage == "PREVIOUS_RANK_RESULTS":
                print("🏆 Detected Stage: PREVIOUS_RANK_RESULTS")
                accept_previous_rank_results()
                detection_group = "PRE_GAME"
            elif stage == "OVERTAKE_BREAK_SCORE":
                print("🏆 Detected Stage: OVERTAKE_BREAK_SCORE")
                accept_overtake_break_score()
                detection_group = "POST_GAME"
                last_stage = None
            elif stage == "TOO_MANY_TREASURES":
                print("💎 Detected Stage: TOO_MANY_TREASURES")
                accept_too_many_treasures()
                detection_group = "PRE_GAME"
            elif stage == "RELIC_COMPLETE":
                print("🏺 Detected Stage: RELIC_COMPLETE")
                open_relic_complete()
                detection_group = "PRE_GAME"
            elif stage == "RELIC_CLAIM":
                print("🏺 Detected Stage: RELIC_CLAIM")
                accept_relic_claim()
                detection_group = "PRE_GAME"
            elif stage == "ANTI_BOT":
                if interactive_window:
                    raise verification_required(device_screen)
                print("⚠️ Detected Stage: ANTI_BOT")
                handle_anti_bot(device_screen)
                last_stage = None
            elif stage == "CONNECTION_LOST":
                print("🔌 Detected Stage: CONNECTION_LOST")
                if interactive_window:
                    detection_group = recover_game_connection(
                        wait, on_status, updates, resume_round=statistics is not None)
                    if statistics is not None:
                        if detection_group == 'POST_GAME':
                            skip_recovered_result = statistics.current is None
                        else:
                            statistics.leave_round('Connection restored at the main menu')
                    if updates.login_required and on_status:
                        on_status('กรุณา Login')
                    last_stage = None
                    is_first_game = True
                    continue
                if statistics is not None:
                    statistics.leave_round('Connection lost before a result was observed')
                device_reset_app(
                                 startup_handler=lambda: updates.handle_if_needed(force=True))
                wait(5)
                close_announcement_dialog()
                session_start_time = time.time()
                session_reset_interval = random.uniform(*SESSION_RESET_INTERVAL)
                detection_group = "PRE_GAME"
                last_stage = None
                is_first_game = True
            elif stage == "INACTIVE":
                print("💤 Detected Stage: INACTIVE")
                handle_inactive()
                last_stage = None
            wait(0.25)

    try:
        print("🚀 cookierun-classic-autorun started")
        print("⚠️ Screen must be 1280x720 resolution for the bot to work properly.")

        if options is None:
            options = prompt_user_options()
        device_port = options.get('device_port', DEVICE_PORT)
        set_device(DEVICE_IP, device_port)
        keep_successful_screenshots(options.get('keep_success_screenshots', False))
        print(f"📱 Connecting to device at {DEVICE_IP}:{device_port}...")

        mode = options.get('run_mode', 'auto') if interactive_window else 'auto'
        recovery = AutoRecovery(device_port)
        try:
            device_connect()
        except (RuntimeError, TimeoutExpired):
            if not interactive_window or mode != 'auto':
                raise
            recovery.recover(0, wait, on_status)
        load_templates()

        if mode == 'auto':
            statistics = (statistics_factory or RunStatistics)()
        round_limit = options.get('round_limit', 0) if interactive_window else 0
        if on_status:
            on_status('Running')
        last_lives_time = time.time()
        while True:
            try:
                return run_loop(recovering=recovery.completed is not None)
            except (TimeoutExpired, CalledProcessError, FrozenGame) as error:
                if not interactive_window or mode != 'auto':
                    raise
                if not isinstance(error, FrozenGame) and not is_device_failure(error):
                    raise
                wait(0)
                completed = statistics.session['summary']['completed']
                print('[WARN] Game Screen Frozen' if isinstance(error, FrozenGame) else '[WARN] ADB Unavailable')
                recovery.recover(completed, wait, on_status)
    except KeyboardInterrupt:
        if interactive_window:
            return 'Stopped by User'
        print("🛑 Bot stopped by user.")
    except Exception as e:
        if interactive_window:
            if on_error is not None:
                on_error(e)
            raise
        print(f"❌ An error occurred: {e}")
    finally:
        if statistics is not None:
            statistics.close()


def capture_round_result(statistics, screen, wait=None):
    if statistics.current is not None and statistics.current['status'] == 'completed':
        return
    count, evidence, rewards, reasons = read_result_screen(screen)
    if wait is not None:
        wait(0)
    statistics.complete()
    statistics.record_rewards(rewards)
    for name, label in (('coins', 'Coins'), ('exp', 'EXP')):
        if name in reasons:
            print(f'⚠️ {label}: {reasons[name]}')
    if count is not None:
        statistics.record_boxes(count, evidence)


def capture_box_types(statistics):
    current = statistics.current
    if current is None or current['status'] != 'completed':
        return
    if current.get('box_types') is not None or current.get('boxes') == 0:
        return
    counts, evidence, reason = read_box_types(current.get('boxes'))
    if counts is None:
        if reason is None:
            return
        current['box_types_source'] = evidence
        print(f'⚠️ Box types: {reason}.')
        print(f'📸 Mystery Box screenshot saved: {evidence}')
        statistics.save()
        return
    if current.get('boxes') is None:
        count = sum(counts.values())
        statistics.record_boxes(count, evidence)
    if statistics.record_box_types(counts, evidence) and counts['unknown']:
        unit = 'box' if counts['unknown'] == 1 else 'boxes'
        print(f'⚠️ Box types: Could not classify {counts["unknown"]} {unit}.')
    statistics.save()
