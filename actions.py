import numpy as np
import cv2
import random
from subprocess import SubprocessError
import time

from adb import device_tap, safe_device_tap, safe_device_scroll, device_capture_screen
from config import (
    ACCEPT_ALL_LIVES_RECEIVED_AND_SENT_BUTTON,
    ACCEPT_CONGRATULATIONS_BUTTON,
    ACCEPT_DAILY_CHECKIN_BOOST_SET_BUTTON,
    ACCEPT_DAILY_CHECKIN_BUTTON,
    ACCEPT_DAILY_TREASURE_BUTTON,
    ACCEPT_DAILY_NEW_BUTTON,
    ACCEPT_ENTER_LEAGUE_BUTTON,
    ACCEPT_LEAGUE_RESULTS_BUTTON,
    ACCEPT_LEVEL_UP_BUTTON,
    ACCEPT_MYSTERY_BOX_BUTTON,
    ACCEPT_OVERTAKE_BREAK_SCORE_BUTTON,
    ACCEPT_PREVIOUS_RANK_RESULTS_BUTTON,
    ACCEPT_TOO_MANY_TREASURES_BUTTON,
    ALL_LIVES_RECEIVED_AND_SENT_REGION,
    ALL_LIVES_RECEIVED_AND_SENT_TEMPLATE,
    CLOSE_ANNOUNCEMENT_DIALOG_BUTTON,
    CLOSE_SEND_LIFE_DIALOG_BUTTON,
    COMPLETE_FINISH_BUTTON,
    CONFIRM_SEND_LIFE_BUTTON,
    CONFIRM_SEND_LIFE_REGION,
    CONFIRM_SEND_LIFE_TEMPLATE,
    COOKIE_RELAY_ITEM,
    COOKIE_RELAY_USE_BUTTON,
    LIVES_MAX_TOP_SCROLLS,
    LIVES_MAX_DOWN_SCROLLS,
    LIVES_MAX_EMPTY_SCROLLS,
    LIVES_TIMEOUT,
    EXIT_GAME_SETTINGS_BUTTON,
    EXIT_PARTY_RUN_MODE_BUTTON,
    FAST_START_ITEM,
    FAST_START_USE_BUTTON,
    FRIEND_BOTTOM_LEADERBOARD_REGION,
    FRIEND_BOTTOM_LEADERBOARD_TEMPLATE,
    FRIEND_LIST_SWIPE_CENTER,
    FRIEND_SEND_LIFE_REGION,
    FRIEND_SEND_LIFE_TEMPLATE,
    FRIEND_TOP_LEADERBOARD_REGION,
    FRIEND_TOP_LEADERBOARD_TEMPLATE,
    STAGE_MAINMENU_REGION,
    INACTIVE_RELOAD_BUTTON,
    LEADERBOARD_BOTTOM_POSITION,
    LEADERBOARD_TOP_POSITION,
    MAIL_BOX_BUTTON,
    MAIL_BOX_LIVES_TAB_BUTTON,
    MAIL_BOX_CLOSE_BUTTON,
    MULTI_BUY_BUTTON,
    MULTI_PURCHASE_BUTTON,
    NO_LIVES_TO_RECEIVE_REGION,
    NO_LIVES_TO_RECEIVE_TEMPLATE,
    PLAY_BUTTON,
    PURCHASE_BUTTON,
    QUICK_RECEIVE_AND_SEND_LIVES_BUTTON,
    RANDOM_BOOST_ITEM,
    RANDOM_BOOST_REGION,
    RELIC_CLAIM_BUTTON,
    RELIC_CLOSE_BUTTON,
    RELIC_COMPLETE_BUTTON,
    START_BUTTON,
    CONNECTION_LOST_RELOAD_BUTTON,
)
from detection import detect_templates, detect_anti_bot_odd_cards, detect_stage
from screen_text import save_evidence
from startup_updates import StartupUpdates, verification_required
from config import (
    ANTI_BOT_CARD_POS_1, ANTI_BOT_CARD_POS_2, ANTI_BOT_CARD_POS_3,
    ANTI_BOT_CARD_POS_4, ANTI_BOT_CARD_POS_5, ANTI_BOT_CARD_POS_6,
    ANTI_BOT_CARD_WIDTH, ANTI_BOT_CARD_HEIGHT,
)

def start_game(position=START_BUTTON):
    print("🏁 Starting the game...")
    device_tap(*position)
    time.sleep(random.uniform(0.35, 0.6))


def play_game():
    print("🎮 Playing the game...")
    safe_device_tap(PLAY_BUTTON[0], PLAY_BUTTON[1])
    time.sleep(random.uniform(0.35, 0.6))


def purchase_fast_start():
    print("🛒 Purchasing Fast Start...")
    safe_device_tap(FAST_START_ITEM[0], FAST_START_ITEM[1])
    time.sleep(random.uniform(0.5, 0.8))
    safe_device_tap(PURCHASE_BUTTON[0], PURCHASE_BUTTON[1])
    time.sleep(random.uniform(0.8, 1.3))


def purchase_cookie_relay():
    print("🛒 Purchasing Cookie Relay...")
    safe_device_tap(COOKIE_RELAY_ITEM[0], COOKIE_RELAY_ITEM[1])
    time.sleep(random.uniform(0.5, 0.8))
    safe_device_tap(PURCHASE_BUTTON[0], PURCHASE_BUTTON[1])
    time.sleep(random.uniform(1.0, 1.5))


def purchase_random_boost():
    print("🛒 Purchasing Random Boost...")
    safe_device_tap(RANDOM_BOOST_ITEM[0], RANDOM_BOOST_ITEM[1])
    time.sleep(random.uniform(0.5, 0.8))
    safe_device_tap(PURCHASE_BUTTON[0], PURCHASE_BUTTON[1])
    time.sleep(random.uniform(1.0, 1.5))


BOOST_SELECTION_POSITIONS = {
    'Double Coins': (284, 175),
    '+15% Score Bonus': (667, 175),
    '-15% HP Drain': (284, 225),
    'Revive Once with 80 HP': (667, 225),
    '70% Crush Chance': (284, 275),
    '+17% Base Speed': (667, 275),
    'Gold Coin Magic': (284, 324),
    '-30% Collision Damage': (667, 324),
    '+20% HP from Potions': (284, 373),
    'Magnetic Aura': (667, 373),
    '2 Pit Lifts': (284, 422),
}


def selected_boosts(screen):
    if screen is None or screen.shape != (720, 1280, 3):
        return None
    if not detect_templates(screen, ('BOOST_SELECTION_TITLE.png',), (480, 90, 805, 150)):
        return None
    selected = set()
    for name, (x, y) in BOOST_SELECTION_POSITIONS.items():
        checkbox = screen[y - 18:y + 18, x - 18:x + 21]
        hsv = cv2.cvtColor(checkbox, cv2.COLOR_BGR2HSV)
        if cv2.countNonZero(cv2.inRange(hsv, (38, 85, 115), (90, 255, 255))) >= 65:
            selected.add(name)
    return selected


class BoostDisconnected(RuntimeError):
    def __init__(self, submitted):
        super().__init__('Connection lost. Boost purchase interrupted. Check LDPlayer.')
        self.submitted = submitted


def purchase_desired_random_boost(desired_template, desired_name, *, wait=time.sleep, timeout=30,
                                  dismiss_popup=None, boost_choices=(), verify_only=False):
    submitted = verify_only
    if desired_name not in BOOST_SELECTION_POSITIONS:
        raise ValueError(f'Unknown desired boost: {desired_name}')

    def boost_error(message, screen, label):
        if screen is not None:
            try:
                path = save_evidence(screen, label, error=True)
                message += f' Screenshot: {path}'
            except (OSError, ValueError, cv2.error):
                pass
        return RuntimeError(message)

    def capture_boost_screen():
        screen = device_capture_screen()
        while True:
            stage = detect_stage(screen, ['ANTI_BOT', 'CONNECTION_LOST'])
            if stage == 'ANTI_BOT':
                raise verification_required(screen)
            if stage == 'CONNECTION_LOST':
                raise BoostDisconnected(submitted)
            if dismiss_popup is None or not dismiss_popup(screen):
                return screen
            wait(0.6)
            screen = device_capture_screen()

    if verify_only:
        # Multi-Buy may have charged coins before the disconnect.
        for _ in range(8):
            screen = capture_boost_screen()
            if detect_templates(screen, desired_template, RANDOM_BOOST_REGION):
                print(f'✅ Desired Boost detected: {desired_name}!')
                return
            wait(0.5)
        raise boost_error('Boost Unverified After Reconnect.', screen, 'boost-unverified')

    screen = capture_boost_screen()
    selection = selected_boosts(screen)
    if selection is None and detect_stage(screen, ['PURCHASE_ITEM']) == 'PURCHASE_ITEM':
        for name, templates in boost_choices or ((desired_name, desired_template),):
            if detect_templates(screen, templates, RANDOM_BOOST_REGION):
                print(f'✅ Boost Already Active: {name}')
                return

    print("🛒 Purchasing Desired Random Boost...")
    if selection is None:
        device_tap(*RANDOM_BOOST_ITEM)
        wait(0.6)
        screen = capture_boost_screen()
        if selected_boosts(screen) is None:
            device_tap(*MULTI_PURCHASE_BUTTON)
            wait(0.2)
    retry_polls = (3, 8, 13)
    menu_retries = 0
    for poll in range(retry_polls[-1] + 7):
        screen = capture_boost_screen()
        selection = selected_boosts(screen)
        if selection is not None:
            break
        if poll in retry_polls and detect_stage(screen, ['PURCHASE_ITEM']) == 'PURCHASE_ITEM':
            menu_retries += 1
            print(f'Retrying Boost Menu: {menu_retries}/{len(retry_polls)}')
            device_tap(*RANDOM_BOOST_ITEM)
            wait(1.0)
            # The first tap can also reveal a delayed selection dialog.
            screen = capture_boost_screen()
            selection = selected_boosts(screen)
            if selection is not None:
                break
            device_tap(*MULTI_PURCHASE_BUTTON)
        wait(0.2)
    else:
        raise boost_error('Boost selection screen not found. Multi-Buy was not pressed.',
                          screen, 'boost-menu-not-found')

    if selection != {desired_name}:
        if desired_name not in selection:
            device_tap(*BOOST_SELECTION_POSITIONS[desired_name])
        for name in sorted(selection - {desired_name}):
            device_tap(*BOOST_SELECTION_POSITIONS[name])
        wait(0.2)
        for _ in range(6):
            screen = capture_boost_screen()
            if selected_boosts(screen) == {desired_name}:
                break
            wait(0.2)
        else:
            raise boost_error(f'Could not confirm {desired_name} as the only checked boost. Multi-Buy was not pressed.',
                              screen, 'boost-selection-unverified')

    print(f'✅ Boost Confirmed: {desired_name}')
    device_tap(*MULTI_BUY_BUTTON)
    submitted = True
    deadline = time.monotonic() + timeout
    print(f"🔍 Waiting for desired boost to be detected: {desired_name}...")
    while time.monotonic() < deadline:
        wait(0.35)
        screen = capture_boost_screen()
        if detect_templates(screen, desired_template, RANDOM_BOOST_REGION):
            print(f"✅ Desired Boost detected: {desired_name}!")
            return
    raise boost_error(f'Boost purchase timed out. Could not confirm {desired_name} before starting the round.',
                      screen, 'boost-purchase-timeout')


def using_fast_start():
    print("⚡ Using Fast Start...")
    safe_device_tap(FAST_START_USE_BUTTON[0], FAST_START_USE_BUTTON[1])
    time.sleep(random.uniform(0.35, 0.55))


def using_cookie_relay():
    print("🍪 Using Cookie Relay...")
    safe_device_tap(COOKIE_RELAY_USE_BUTTON[0], COOKIE_RELAY_USE_BUTTON[1])
    time.sleep(random.uniform(0.35, 0.55))


def complete_finish():
    print("🏆 Completing the game...")
    safe_device_tap(COMPLETE_FINISH_BUTTON[0], COMPLETE_FINISH_BUTTON[1])
    time.sleep(random.uniform(0.35, 0.6))


def accept_mystery_box():
    print("🎁 Accepting Mystery Box...")
    safe_device_tap(ACCEPT_MYSTERY_BOX_BUTTON[0], ACCEPT_MYSTERY_BOX_BUTTON[1])
    time.sleep(random.uniform(0.35, 0.6))


def accept_congratulations():
    print("🎉 Accepting Congratulations...")
    safe_device_tap(ACCEPT_CONGRATULATIONS_BUTTON[0], ACCEPT_CONGRATULATIONS_BUTTON[1])
    time.sleep(random.uniform(0.35, 0.6))


def accept_level_up():
    print("⬆️ Accepting Level Up...")
    safe_device_tap(ACCEPT_LEVEL_UP_BUTTON[0], ACCEPT_LEVEL_UP_BUTTON[1])
    time.sleep(random.uniform(0.35, 0.6))


def accept_daily_checkin():
    print("📅 Accepting Daily Check-in...")
    safe_device_tap(ACCEPT_DAILY_CHECKIN_BUTTON[0], ACCEPT_DAILY_CHECKIN_BUTTON[1])
    time.sleep(random.uniform(0.35, 0.6))


def accept_daily_checkin_boost_set():
    print("📅 Accepting Daily Check-in Boost Set...")
    safe_device_tap(ACCEPT_DAILY_CHECKIN_BOOST_SET_BUTTON[0], ACCEPT_DAILY_CHECKIN_BOOST_SET_BUTTON[1])
    time.sleep(random.uniform(0.35, 0.6))


def accept_daily_treasure():
    print("💎 Accepting Daily Treasure...")
    safe_device_tap(ACCEPT_DAILY_TREASURE_BUTTON[0], ACCEPT_DAILY_TREASURE_BUTTON[1])
    time.sleep(random.uniform(0.35, 0.6))


def accept_daily_new():
    print("📰 Accepting Daily New...")
    safe_device_tap(ACCEPT_DAILY_NEW_BUTTON[0], ACCEPT_DAILY_NEW_BUTTON[1])
    time.sleep(random.uniform(0.35, 0.6))


def accept_enter_league():
    print("🏆 Accepting Enter League...")
    safe_device_tap(ACCEPT_ENTER_LEAGUE_BUTTON[0], ACCEPT_ENTER_LEAGUE_BUTTON[1])
    time.sleep(random.uniform(0.35, 0.6))


def accept_league_results():
    print("🏆 Accepting League Results...")
    safe_device_tap(ACCEPT_LEAGUE_RESULTS_BUTTON[0], ACCEPT_LEAGUE_RESULTS_BUTTON[1])
    time.sleep(random.uniform(0.35, 0.6))


def accept_previous_rank_results():
    print("🏆 Accepting Previous Rank Results...")
    safe_device_tap(ACCEPT_PREVIOUS_RANK_RESULTS_BUTTON[0], ACCEPT_PREVIOUS_RANK_RESULTS_BUTTON[1])
    time.sleep(random.uniform(0.35, 0.6))

def accept_too_many_treasures():
    print("💎 Accepting Too Many Treasures...")
    safe_device_tap(ACCEPT_TOO_MANY_TREASURES_BUTTON[0], ACCEPT_TOO_MANY_TREASURES_BUTTON[1])
    time.sleep(random.uniform(0.35, 0.6))

def accept_overtake_break_score():
    print("🏆 Accepting Overtake Break Score...")
    safe_device_tap(ACCEPT_OVERTAKE_BREAK_SCORE_BUTTON[0], ACCEPT_OVERTAKE_BREAK_SCORE_BUTTON[1])
    time.sleep(random.uniform(0.35, 0.6))

def open_relic_complete():
    print("🏺 Opening Relic Complete...")
    safe_device_tap(RELIC_COMPLETE_BUTTON[0], RELIC_COMPLETE_BUTTON[1])
    time.sleep(random.uniform(0.35, 0.6))


def accept_relic_claim():
    print("🏺 Accepting Relic Claim...")
    safe_device_tap(RELIC_CLAIM_BUTTON[0], RELIC_CLAIM_BUTTON[1])
    time.sleep(random.uniform(0.35, 0.6))
    safe_device_tap(RELIC_CLOSE_BUTTON[0], RELIC_CLOSE_BUTTON[1])
    time.sleep(5)


def handle_anti_bot(screen):
    print("🤖 Solving Anti-Bot captcha...")
    card_coords = [
        ANTI_BOT_CARD_POS_1, ANTI_BOT_CARD_POS_2, ANTI_BOT_CARD_POS_3,
        ANTI_BOT_CARD_POS_4, ANTI_BOT_CARD_POS_5, ANTI_BOT_CARD_POS_6,
    ]

    odd_indices = detect_anti_bot_odd_cards(screen)
    card_nums = [i + 1 for i in odd_indices]
    print(f"🃏 Found odd cards: Card {card_nums[0]} and Card {card_nums[1]}")

    for idx in odd_indices:
        cx, cy = card_coords[idx]
        # random tap position inside the card, with a small margin
        margin = 20
        tx = random.randint(cx + margin, cx + ANTI_BOT_CARD_WIDTH - margin)
        ty = random.randint(cy + margin, cy + ANTI_BOT_CARD_HEIGHT - margin)
        print(f"  👆 Tapping Card {idx + 1} at ({tx}, {ty})")
        safe_device_tap(tx, ty)
        time.sleep(random.uniform(10, 15))

    print("✅ Anti-Bot captcha solved!")
    time.sleep(random.uniform(0.35, 0.6))


def handle_connection_lost():
    print("🔌 Handling Connection Lost...")
    safe_device_tap(CONNECTION_LOST_RELOAD_BUTTON[0], CONNECTION_LOST_RELOAD_BUTTON[1])
    time.sleep(random.uniform(10, 15))


def handle_inactive():
    print("💤 Handling Inactive state...")
    safe_device_tap(INACTIVE_RELOAD_BUTTON[0], INACTIVE_RELOAD_BUTTON[1])
    time.sleep(5)


def heart_send_confirmed(before, after, button):
    if not isinstance(before, np.ndarray) or not isinstance(after, np.ndarray) or before.shape != after.shape:
        return False
    x, y, w, h = button
    height, width = after.shape[:2]
    left = max(0, x - 150)
    stable_row = before[y:y + h, left:x - 10]
    returned_row = after[y:y + h, left:x - 10]
    if not stable_row.size or max(cv2.mean(cv2.absdiff(stable_row, returned_row))[:3]) > 18:
        return False
    region = (max(0, x - 8), max(0, y - 8), min(width, x + w + 8), min(height, y + h + 8))
    return not detect_templates(after, FRIEND_SEND_LIFE_TEMPLATE, region)


def heart_list_moved(before, after):
    if not isinstance(before, np.ndarray) or not isinstance(after, np.ndarray) or before.shape != after.shape:
        return False
    # Compare the name area even on leaderboards with no scores.
    first = before[274:615, 335:490]
    second = after[274:615, 335:490]
    return bool(first.size and np.mean(np.max(cv2.absdiff(first, second), axis=2) > 24) > 0.012)


def scroll_friends_list(stalled, wait):
    x, y = FRIEND_LIST_SWIPE_CENTER
    # Keep each gesture inside the list and overlap the previous view.
    # If a swipe is ignored, change its lane and length on the next try.
    offset, distance = ((0, 55), (-65, 65), (65, 75))[min(stalled, 2)]
    safe_device_scroll(x + offset, y, direction='up', distance=distance, duration=300)
    wait(0.4)
    screen = device_capture_screen()
    # Never tap a row while it is still moving after a swipe.
    for _ in range(4):
        if not friends_tab_visible(screen):
            return screen
        wait(0.1)
        current = device_capture_screen()
        if not friends_tab_visible(current) or not heart_list_moved(screen, current):
            return current
        screen = current
    report_heart_failure(screen, 'Scroll Unstable')
    return None


def report_heart_failure(screen, reason):
    message = f'Heart Scan Failed: {reason}'
    try:
        path = save_evidence(screen, 'heart-scan', error=True)
        message += f'. Screenshot: {path}'
    except (OSError, RuntimeError, ValueError, cv2.error):
        pass
    print(f'⚠️ {message}')


def friends_tab_visible(screen):
    # Template correlation also matches the dimmed tab behind a modal.
    if detect_stage(screen, ['MAINMENU']) != 'MAINMENU':
        return False
    left, top, right, bottom = STAGE_MAINMENU_REGION
    tab = screen[top:bottom, left:right]
    return cv2.mean(tab)[1] >= 165


def wait_for_friends_screen(screen, popups, wait, *, closing=False):
    deadline = time.monotonic() + 5
    next_close = time.monotonic() + 1 if closing else 0
    while True:
        if not popups.dismiss_popup(screen, friend_only=True):
            close = heart_dialog_button(screen, sent=True)
            if close is not None:
                if time.monotonic() >= next_close:
                    device_tap(*close)
                    next_close = time.monotonic() + 1
            elif friends_tab_visible(screen):
                return screen
        if time.monotonic() >= deadline:
            report_heart_failure(screen, 'Receipt Stuck' if closing else 'Friends Tab Unavailable')
            return None
        wait(0.1)
        screen = device_capture_screen()


def heart_dialog_button(screen, *, sent):
    if sent:
        title = 'FRIEND_SEND_SUCCESS.png'
        title_region = (400, 155, 880, 405)
        button_region = (460, 370, 820, 605)
    else:
        title = 'FRIEND_SEND_PROMPT.png'
        title_region = (320, 180, 1020, 405)
        button_region = (640, 370, 980, 580)
    if not detect_templates(screen, (title,), title_region):
        return None
    for templates in (CONFIRM_SEND_LIFE_TEMPLATE,
                      ('FRIEND_SEND_CONFIRM_TEXT.png', 'FRIEND_SEND_CONFIRM_TEXT_LARGE.png')):
        buttons = detect_templates(screen, templates, button_region)
        if buttons:
            x, y, width, height = buttons[0]
            return x + width // 2, y + height // 2
    return None


def send_visible_heart(screen, button, popups, wait):
    x, y, width, height = button
    device_tap(x + width // 2, y + height // 2)
    deadline = time.monotonic() + 5
    submitted = False
    while True:
        current = device_capture_screen()
        if popups.dismiss_popup(current, friend_only=True):
            print(f'[WARN] Friend Info Opened (y={y})')
            wait(0.1)
            return wait_for_friends_screen(device_capture_screen(), popups, wait), False

        # A delayed receipt can arrive before the next send prompt.
        close = heart_dialog_button(current, sent=True)
        if close is not None:
            device_tap(*close)
            returned = wait_for_friends_screen(device_capture_screen(), popups, wait, closing=True)
            if not submitted:
                return returned, heart_send_confirmed(screen, returned, button)
            # A receipt can disappear before the original button changes.
            for attempt in range(4):
                if returned is None or heart_list_moved(screen, returned):
                    return returned, True
                region = (x - 6, y - 6, x + width + 6, y + height + 6)
                if not detect_templates(returned, FRIEND_SEND_LIFE_TEMPLATE, region):
                    return returned, True
                if attempt < 3:
                    wait(0.1)
                    returned = wait_for_friends_screen(device_capture_screen(), popups, wait)
            report_heart_failure(returned, 'Row Not Updated')
            return None, True

        if submitted and friends_tab_visible(current) and heart_send_confirmed(screen, current, button):
            return current, True
        if not submitted:
            confirm = heart_dialog_button(current, sent=False)
            if confirm is not None:
                device_tap(*confirm)
                submitted = True
                deadline = time.monotonic() + 5
                continue

        if time.monotonic() >= deadline:
            reason = 'Send Result Missing' if submitted else 'Send Prompt Missing'
            if friends_tab_visible(current):
                print(f'⚠️ {reason}')
                return current, False
            report_heart_failure(current, reason)
            return None, False
        wait(0.1)


def handle_send_friend_life(on_progress=None, *, until_exhausted=False, wait=None, initial_screen=None):
    wait = time.sleep if wait is None else wait
    popups = StartupUpdates()
    sent = 0
    print("💌 Handling Send Friend Life...")
    deadline = None if until_exhausted else time.monotonic() + LIVES_TIMEOUT
    if until_exhausted:
        print("💌 Scanning Friend")
    else:
        top_scroll = 0
        while True:
            screen = device_capture_screen()
            if popups.dismiss_popup(screen, friend_only=True):
                wait(0.5)
                continue
            if detect_templates(screen, FRIEND_TOP_LEADERBOARD_TEMPLATE, FRIEND_TOP_LEADERBOARD_REGION):
                print("✅ Top of Friend Leaderboard reached.")
                break
            if top_scroll >= LIVES_MAX_TOP_SCROLLS or time.monotonic() >= deadline:
                print("⚠️ Friend leaderboard top search limit reached. Skipping heart sending.")
                return False
            if top_scroll == 0:
                print("🔍 Looking for Start of Friends List")
            safe_device_scroll(*LEADERBOARD_BOTTOM_POSITION,
                               direction='down', distance=300, duration=150)
            wait(random.uniform(0.8, 1.4))
            top_scroll += 1

    no_button_scroll_count = 0
    down_scroll_count = 0
    stalled = 0
    before_scroll = None
    bottom_seen = False
    looking_for_hearts = False
    next_screen = initial_screen
    next_screen_checked = False
    unverified = 0
    after_scroll = False
    while True:
        if deadline is not None and (time.monotonic() >= deadline or down_scroll_count >= LIVES_MAX_DOWN_SCROLLS):
            print("⚠️ Heart sending time/scroll limit reached. Returning to the main loop.")
            break
        screen = next_screen if next_screen is not None else device_capture_screen()
        next_screen = None
        if until_exhausted:
            if not next_screen_checked:
                screen = wait_for_friends_screen(screen, popups, wait)
                if screen is None:
                    return False
            next_screen_checked = False
        elif popups.dismiss_popup(screen, friend_only=True):
            bottom_seen = False
            before_scroll = None
            stalled = 0
            wait(0.5)
            continue
        send_life_button_coords = detect_templates(
            screen, FRIEND_SEND_LIFE_TEMPLATE, FRIEND_SEND_LIFE_REGION, all_rows=until_exhausted)
        at_bottom = not send_life_button_coords and detect_templates(
            screen, FRIEND_BOTTOM_LEADERBOARD_TEMPLATE, FRIEND_BOTTOM_LEADERBOARD_REGION)
        if at_bottom:
            if bottom_seen or not until_exhausted:
                print("✅ No More Hearts to Send")
                return True
            bottom_seen = True
            wait(0.5)
            continue
        bottom_seen = False
        if send_life_button_coords:
            looking_for_hearts = False
            no_button_scroll_count = 0
            stalled = 0
            before_scroll = None
            send_life_button_coords = sorted(send_life_button_coords, key=lambda b: b[1])
            if until_exhausted:
                # Rebuild the row list from the returned frame after each send.
                button = send_life_button_coords[0]
                source = 'After Scroll' if after_scroll else 'Visible Row'
                try:
                    next_screen, confirmed = send_visible_heart(screen, button, popups, wait)
                except SubprocessError:
                    print(f'[WARN] Heart ADB: {source} (y={button[1]})')
                    raise
                next_screen_checked = True
                if confirmed:
                    unverified = 0
                    sent += 1
                    print(f'✅ Heart Sent: Total {sent}')
                    if on_progress:
                        on_progress()
                elif next_screen is not None:
                    unverified += 1
                    print(f'[WARN] Heart Unverified: {source} (y={button[1]})')
                after_scroll = False
                if next_screen is None:
                    return False
                if unverified >= 2:
                    report_heart_failure(next_screen, 'Two Sends Unverified')
                    return False
                continue
            for x, y, w, h in send_life_button_coords:
                if deadline is not None and time.monotonic() >= deadline:
                    print("⚠️ Heart sending time limit reached.")
                    return False
                safe_device_tap(x + w // 2, y + h // 2)
                wait(random.uniform(0.7, 1.1))
                confirm_screen = device_capture_screen()
                if popups.dismiss_popup(confirm_screen, friend_only=True):
                    wait(0.5)
                    break
                safe_device_tap(*CONFIRM_SEND_LIFE_BUTTON)
                wait(random.uniform(0.7, 1.1))
                safe_device_tap(*CLOSE_SEND_LIFE_DIALOG_BUTTON)
                wait(random.uniform(0.5, 0.8))
                close_screen = device_capture_screen()
                dismissed = popups.dismiss_popup(close_screen, friend_only=True)
                if not dismissed and heart_send_confirmed(screen, close_screen, (x, y, w, h)):
                    sent += 1
                    print(f'✅ Heart Sent: Total {sent}')
                    if on_progress:
                        on_progress()
                    screen = close_screen
                else:
                    print('⚠️ Heart Send Unverified')
        else:
            unverified = 0
            if until_exhausted:
                if before_scroll is not None:
                    stalled = 0 if heart_list_moved(before_scroll, screen) else stalled + 1
                if stalled >= 3:
                    report_heart_failure(screen, 'Scroll Stalled')
                    return False
                before_scroll = screen
            else:
                no_button_scroll_count += 1
                if no_button_scroll_count >= LIVES_MAX_EMPTY_SCROLLS:
                    print(f"⚠️ No send life buttons found for {LIVES_MAX_EMPTY_SCROLLS} consecutive checks. Giving up.")
                    break
            if not looking_for_hearts:
                print("🔍 Looking for More Hearts")
                looking_for_hearts = True
            if until_exhausted:
                try:
                    next_screen = scroll_friends_list(stalled, wait)
                except SubprocessError:
                    print('[WARN] Heart ADB: Scrolling')
                    raise
                if next_screen is None:
                    return False
                after_scroll = True
            else:
                safe_device_scroll(*LEADERBOARD_TOP_POSITION, direction='up', distance=75, duration=250)
                wait(random.uniform(0.6, 1.0))
            down_scroll_count += 1
    return False


def handle_quick_receive_and_send_lives():
    print("✉️ Handling Quick Receive and Send Lives...")
    time.sleep(random.uniform(0.35, 0.6))
    # Tap the "Mail" button
    safe_device_tap(MAIL_BOX_BUTTON[0], MAIL_BOX_BUTTON[1])
    time.sleep(random.uniform(0.35, 0.6))
    # Tap the "Lives" tab
    safe_device_tap(MAIL_BOX_LIVES_TAB_BUTTON[0], MAIL_BOX_LIVES_TAB_BUTTON[1])
    time.sleep(random.uniform(0.35, 0.6))
    screen = device_capture_screen()
    # No lives to receive
    if detect_templates(screen, NO_LIVES_TO_RECEIVE_TEMPLATE, NO_LIVES_TO_RECEIVE_REGION):
        print("✉️ No lives to receive. Proceeding to send lives...")
        # Close the mail dialog
        safe_device_tap(MAIL_BOX_CLOSE_BUTTON[0], MAIL_BOX_CLOSE_BUTTON[1])
        return
    # Receive all lives
    print("✉️ Receiving all lives...")
    safe_device_tap(QUICK_RECEIVE_AND_SEND_LIVES_BUTTON[0], QUICK_RECEIVE_AND_SEND_LIVES_BUTTON[1])
    time.sleep(random.uniform(0.35, 0.6))
    # Tap all send life buttons
    deadline = time.monotonic() + LIVES_TIMEOUT
    while True:
        if time.monotonic() >= deadline:
            print("⚠️ Quick heart workflow timed out. Closing mailbox.")
            safe_device_tap(MAIL_BOX_CLOSE_BUTTON[0], MAIL_BOX_CLOSE_BUTTON[1])
            return
        # Check if all lifes received and sent!, so break the loop
        screen = device_capture_screen()
        all_lives_received_and_sent = detect_templates(screen, ALL_LIVES_RECEIVED_AND_SENT_TEMPLATE, ALL_LIVES_RECEIVED_AND_SENT_REGION)
        if all_lives_received_and_sent:
            print("✉️ All lives received and sent. Done!")
            # Tap the "Confirm" button
            safe_device_tap(ACCEPT_ALL_LIVES_RECEIVED_AND_SENT_BUTTON[0], ACCEPT_ALL_LIVES_RECEIVED_AND_SENT_BUTTON[1])
            time.sleep(random.uniform(0.35, 0.6))
            # Close the mail dialog
            safe_device_tap(MAIL_BOX_CLOSE_BUTTON[0], MAIL_BOX_CLOSE_BUTTON[1])
            time.sleep(random.uniform(0.35, 0.6))
            break
        # Send lifes to friends
        confirm_send_life_button_coords = detect_templates(screen, CONFIRM_SEND_LIFE_TEMPLATE, CONFIRM_SEND_LIFE_REGION)
        if confirm_send_life_button_coords:
            print("✉️ Sending lives to friends...")
            safe_device_tap(CONFIRM_SEND_LIFE_BUTTON[0], CONFIRM_SEND_LIFE_BUTTON[1])
            time.sleep(random.uniform(0.35, 0.6))
        else:
            time.sleep(0.25)
    print("✉️ Quick Receive and Send Lives completed.")


def close_announcement_dialog():
    print("🖱️ Closing announcement dialog...")
    for i in range(5):
        print(f"🖱️ Tapping close announcement dialog button {i+1}/5")
        safe_device_tap(CLOSE_ANNOUNCEMENT_DIALOG_BUTTON[0], CLOSE_ANNOUNCEMENT_DIALOG_BUTTON[1])
        time.sleep(random.uniform(0.35, 0.6))
    time.sleep(random.uniform(0.35, 0.6))
    device_screen = device_capture_screen()
    if detect_stage(device_screen, ["PARTY_RUN"]) == "PARTY_RUN":
        close_party_run_mode()
    elif detect_stage(device_screen, ["GAME_SETTINGS"]) == "GAME_SETTINGS":
        close_game_settings()


def close_party_run_mode():
    print("🖱️ Closing Party Run mode...")
    safe_device_tap(EXIT_PARTY_RUN_MODE_BUTTON[0], EXIT_PARTY_RUN_MODE_BUTTON[1])
    time.sleep(random.uniform(0.35, 0.6))


def close_game_settings():
    print("🖱️ Closing Game Settings...")
    safe_device_tap(EXIT_GAME_SETTINGS_BUTTON[0], EXIT_GAME_SETTINGS_BUTTON[1])
    time.sleep(random.uniform(0.35, 0.6))
