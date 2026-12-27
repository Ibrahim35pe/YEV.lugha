#!/usr/bin/env python3
"""Regenerate the Markdown emoji shortcode table.

Source of truth for the base table: Unicode emoji-test.txt
(UTS #51, version 15.1 in this environment at
/usr/share/unicode/emoji/emoji-test.txt). Every
fully-qualified and component emoji gets a shortcode from
its Unicode name, snake_cased ("grinning face" ->
:grinning_face:, "waving hand: medium skin tone" ->
:waving_hand_medium_skin_tone:, "flag: United States" ->
:flag_united_states:, "keycap: #" -> :keycap_hash:).

On top of that sits a curated GitHub (gemoji) alias layer
below -- :+1:, :tada:, :rocket:, :white_check_mark: and
friends -- including every alias the previous hand-written
subset supported, with its exact glyph preserved. GitHub
custom image emoji (:shipit: and the like) have no Unicode
glyph and stay literal, as do unknown names.

The table is emitted into std/markdown.yev between the
BEGIN/END GENERATED EMOJI TABLE markers as packed sorted
name/glyph strings with base-62 offset tables, looked up
by binary search in md_emoji. Run:

    python3 scripts/gen_markdown_emoji.py [emoji-test.txt]
"""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_SRC = "/usr/share/unicode/emoji/emoji-test.txt"

# GitHub-style aliases. Every glyph must be an RGI emoji
# (the generator asserts this against emoji-test.txt, up
# to a variation selector), so a typo here fails loudly.
ALIASES = {
    # The previous hand-written subset, glyphs preserved.
    "smile": "😄", "smiley": "😄", "grin": "😁", "joy": "😂",
    "laughing": "😆", "wink": "😉", "heart": "❤️",
    "broken_heart": "💔", "thumbsup": "👍", "+1": "👍",
    "thumbsdown": "👎", "-1": "👎", "clap": "👏", "fire": "🔥",
    "star": "⭐", "sparkles": "✨", "tada": "🎉", "rocket": "🚀",
    "bug": "🐛", "warning": "⚠️", "x": "❌",
    "white_check_mark": "✅", "heavy_check_mark": "✅",
    "bulb": "💡", "book": "📖", "memo": "📝", "eyes": "👀",
    "thinking": "🤔", "cry": "😢", "sob": "😭", "angry": "😠",
    "sunglasses": "😎", "wave": "👋", "pray": "🙏",
    "muscle": "💪", "coffee": "☕", "zap": "⚡", "lock": "🔒",
    "key": "🔑", "mag": "🔍", "wrench": "🔧", "gear": "⚙️",
    "package": "📦", "link": "🔗", "calendar": "📅",
    "clock": "🕐", "sun": "☀️", "sunny": "☀️", "moon": "🌙",
    "earth_africa": "🌍", "100": "💯", "question": "❓",
    "exclamation": "❗", "information_source": "ℹ️",
    # Faces (GitHub names that differ from Unicode names).
    "grinning": "😀", "satisfied": "😆", "sweat_smile": "😅",
    "rofl": "🤣", "relaxed": "☺️", "blush": "😊",
    "innocent": "😇", "heart_eyes": "😍",
    "kissing_heart": "😘", "kissing": "😗",
    "kissing_smiling_eyes": "😙", "kissing_closed_eyes": "😚",
    "yum": "😋", "stuck_out_tongue": "😛",
    "stuck_out_tongue_winking_eye": "😜",
    "stuck_out_tongue_closed_eyes": "😝",
    "money_mouth_face": "🤑", "nerd_face": "🤓",
    "hugging_face": "🤗", "smirk": "😏", "no_mouth": "😶",
    "neutral_face": "😐", "expressionless": "😑",
    "unamused": "😒", "rolling_eyes": "🙄", "flushed": "😳",
    "disappointed": "😞", "worried": "😟", "rage": "😡",
    "pout": "😡", "pensive": "😔", "confused": "😕",
    "persevere": "😣", "confounded": "😖", "tired_face": "😫",
    "weary": "😩", "triumph": "😤", "open_mouth": "😮",
    "scream": "😱", "fearful": "😨", "cold_sweat": "😰",
    "hushed": "😯", "frowning": "😦", "anguished": "😧",
    "disappointed_relieved": "😥", "sleepy": "😪",
    "sweat": "😓", "dizzy_face": "😵", "astonished": "😲",
    "zipper_mouth_face": "🤐", "mask": "😷",
    "face_with_thermometer": "🤒",
    "face_with_head_bandage": "🤕", "nauseated_face": "🤢",
    "sneezing_face": "🤧", "hot_face": "🥵", "cold_face": "🥶",
    "woozy_face": "🥴", "exploding_head": "🤯",
    "cowboy_hat_face": "🤠", "partying_face": "🥳",
    "disguised_face": "🥸", "pleading_face": "🥺",
    "yawning_face": "🥱", "shushing_face": "🤫",
    "hand_over_mouth": "🤭", "saluting_face": "🫡",
    "melting_face": "🫠", "smiling_face_with_tear": "🥲",
    "face_holding_back_tears": "🥹", "dotted_line_face": "🫥",
    "face_with_open_eyes_and_hand_over_mouth": "🫢",
    "face_with_peeking_eye": "🫣", "lying_face": "🤥",
    "face_vomiting": "🤮", "sunglasses_face": "😎",
    "star_struck": "🤩", "zany_face": "🤪", "shushing": "🤫",
    "thinking_face": "🤔", "raised_eyebrow": "🤨",
    "face_with_raised_eyebrow": "🤨", "monocle_face": "🧐",
    "face_with_monocle": "🧐", "grimacing": "😬",
    "relieved": "😌", "sleeping": "😴", "drooling_face": "🤤",
    "unamused_face": "😒", "dizzy": "💫", "boom": "💥",
    "collision": "💥", "sweat_drops": "💦", "dash": "💨",
    "hole": "🕳️", "bomb": "💣", "speech_balloon": "💬",
    "anger": "💢", "thought_balloon": "💭", "zzz": "💤",
    # Hands and body.
    "hand": "✋", "raised_hand": "✋", "vulcan_salute": "🖖",
    "ok_hand": "👌", "pinched_fingers": "🤌",
    "pinching_hand": "🤏", "v": "✌️",
    "crossed_fingers": "🤞", "love_you_gesture": "🤟",
    "metal": "🤘", "call_me_hand": "🤙",
    "point_left": "👈", "point_right": "👉",
    "point_up": "☝️", "point_up_2": "👆", "point_down": "👇",
    "middle_finger": "🖕", "writing_hand": "✍️",
    "handshake": "🤝", "fist": "✊", "facepunch": "👊",
    "punch": "👊", "fist_oncoming": "👊", "fist_left": "🤛",
    "fist_right": "🤜", "raised_hands": "🙌",
    "open_hands": "👐", "palms_up_together": "🤲",
    "palms_down": "🫳", "palms_up": "🫴", "ear": "👂",
    "nose": "👃", "footprints": "👣", "eye": "👁️",
    "tongue": "👅", "lips": "👄", "kiss": "💋",
    "cupid": "💘", "gift_heart": "💝",
    "sparkling_heart": "💖", "heartpulse": "💗",
    "heartbeat": "💓", "revolving_hearts": "💞",
    "two_hearts": "💕", "heart_decoration": "💟",
    "heart_exclamation": "❣️", "orange_heart": "🧡",
    "yellow_heart": "💛", "green_heart": "💚",
    "blue_heart": "💙", "purple_heart": "💜",
    "black_heart": "🖤", "white_heart": "🤍",
    "brown_heart": "🤎", "mending_heart": "❤️‍🩹",
    "heart_on_fire": "❤️‍🔥",
    # Symbols and signs.
    "ballot_box_with_check": "☑️",
    "negative_squared_cross_mark": "❎",
    "heavy_plus_sign": "➕", "heavy_minus_sign": "➖",
    "heavy_division_sign": "➗", "curly_loop": "➰",
    "loop": "➿", "part_alternation_mark": "〽️",
    "eight_spoked_asterisk": "✳️",
    "eight_pointed_black_star": "✴️", "sparkle": "❇️",
    "bangbang": "‼️", "interrobang": "⁉️",
    "grey_question": "❔", "grey_exclamation": "❕",
    "heavy_exclamation_mark": "❗", "wavy_dash": "〰️",
    "copyright": "©️", "registered": "®️", "tm": "™️",
    "hash": "#️⃣", "asterisk": "*️⃣", "zero": "0️⃣",
    "one": "1️⃣", "two": "2️⃣", "three": "3️⃣", "four": "4️⃣",
    "five": "5️⃣", "six": "6️⃣", "seven": "7️⃣",
    "eight": "8️⃣", "nine": "9️⃣", "keycap_ten": "🔟",
    "capital_abcd": "🔠", "abcd": "🔡", "symbols": "🔣",
    "abc": "🔤", "a": "🅰️", "ab": "🆎", "b": "🅱️",
    "cl": "🆑", "cool": "🆒", "free": "🆓", "id": "🆔",
    "m": "Ⓜ️", "new": "🆕", "ng": "🆖", "o2": "🅾️",
    "ok": "🆗", "parking": "🅿️", "sos": "🆘", "up": "🆙",
    "vs": "🆚", "koko": "🈁", "sa": "🈂️", "u6708": "🈷️",
    "u6709": "🈶", "u6307": "🈯", "ideograph_advantage": "🉐",
    "u5272": "🈹", "u7121": "🈚", "u7981": "🈲",
    "accept": "🉑", "u7533": "🈸", "u5408": "🈴",
    "u7a7a": "🈳", "congratulations": "㊗️",
    "secret": "㊙️", "u55b6": "🈺", "u6e80": "🈵",
    "red_circle": "🔴", "orange_circle": "🟠",
    "yellow_circle": "🟡", "green_circle": "🟢",
    "blue_circle": "🔵", "purple_circle": "🟣",
    "black_circle": "⚫", "white_circle": "⚪",
    "brown_circle": "🟤", "red_square": "🟥",
    "orange_square": "🟧", "yellow_square": "🟨",
    "green_square": "🟩", "blue_square": "🟦",
    "purple_square": "🟪", "black_large_square": "⬛",
    "white_large_square": "⬜", "black_medium_square": "◼️",
    "white_medium_square": "◻️",
    "black_medium_small_square": "◾",
    "white_medium_small_square": "◽",
    "black_small_square": "▪️", "white_small_square": "▫️",
    "large_orange_diamond": "🔶", "large_blue_diamond": "🔷",
    "small_orange_diamond": "🔸", "small_blue_diamond": "🔹",
    "small_red_triangle": "🔺", "small_red_triangle_down": "🔻",
    "diamond_shape_with_a_dot_inside": "💠",
    "radio_button": "🔘", "white_square_button": "🔳",
    "black_square_button": "🔲", "checkered_flag": "🏁",
    "triangular_flag_on_post": "🚩", "crossed_flags": "🎌",
    "black_flag": "🏴", "white_flag": "🏳️",
    "rainbow_flag": "🏳️‍🌈", "pirate_flag": "🏴‍☠️",
    # Common country-code flag aliases (GitHub :us: style,
    # plus the :flag-us: hyphenated form).
    "us": "🇺🇸", "gb": "🇬🇧", "uk": "🇬🇧", "fr": "🇫🇷",
    "de": "🇩🇪", "es": "🇪🇸", "it": "🇮🇹", "jp": "🇯🇵",
    "cn": "🇨🇳", "in": "🇮🇳", "br": "🇧🇷", "ca": "🇨🇦",
    "au": "🇦🇺", "mx": "🇲🇽", "kr": "🇰🇷", "ru": "🇷🇺",
    "eg": "🇪🇬", "sa_flag": "🇸🇦", "ae": "🇦🇪", "tr": "🇹🇷",
    "nl": "🇳🇱", "se": "🇸🇪", "no": "🇳🇴", "dk": "🇩🇰",
    "fi": "🇫🇮", "pl": "🇵🇱", "pt": "🇵🇹", "gr": "🇬🇷",
    "ch": "🇨🇭", "at": "🇦🇹", "be": "🇧🇪", "ie": "🇮🇪",
    "nz": "🇳🇿", "za": "🇿🇦", "ar": "🇦🇷", "cl_flag": "🇨🇱",
    "co": "🇨🇴", "pe": "🇵🇪", "ve": "🇻🇪", "id_flag": "🇮🇩",
    "th": "🇹🇭", "vn": "🇻🇳", "ph": "🇵🇭", "my": "🇲🇾",
    "sg": "🇸🇬", "pk": "🇵🇰", "bd": "🇧🇩", "ng_flag": "🇳🇬",
    "ke": "🇰🇪", "ma": "🇲🇦", "dz": "🇩🇿", "iq": "🇮🇶",
    "ir": "🇮🇷", "il": "🇮🇱", "ua": "🇺🇦", "cz": "🇨🇿",
    "hu": "🇭🇺", "ro": "🇷🇴", "bg": "🇧🇬", "hr": "🇭🇷",
    "sk": "🇸🇰", "si": "🇸🇮", "lt": "🇱🇹", "lv": "🇱🇻",
    "ee": "🇪🇪", "is": "🇮🇸", "lu": "🇱🇺", "mt": "🇲🇹",
    "cy": "🇨🇾",
    # Objects, dev, and everyday GitHub names.
    "mag_right": "🔎", "lock_with_ink_pen": "🔏",
    "closed_lock_with_key": "🔐", "unlock": "🔓",
    "hammer": "🔨", "pick": "⛏️", "hammer_and_pick": "⚒️",
    "hammer_and_wrench": "🛠️", "dagger": "🗡️",
    "crossed_swords": "⚔️", "gun": "🔫", "shield": "🛡️",
    "smoking": "🚬", "skull": "💀", "poop": "💩",
    "shit": "💩", "hankey": "💩", "clown_face": "🤡",
    "japanese_ogre": "👹", "japanese_goblin": "👺",
    "ghost": "👻", "alien": "👽", "space_invader": "👾",
    "robot": "🤖", "smiley_cat": "😺", "smile_cat": "😸",
    "joy_cat": "😹", "heart_eyes_cat": "😻",
    "smirk_cat": "😼", "kissing_cat": "😽",
    "scream_cat": "🙀", "crying_cat_face": "😿",
    "pouting_cat": "😾", "see_no_evil": "🙈",
    "hear_no_evil": "🙉", "speak_no_evil": "🙊",
    "monkey_face": "🐵", "monkey": "🐒", "dog": "🐶",
    "cat": "🐱", "mouse": "🐭", "hamster": "🐹",
    "rabbit": "🐰", "fox_face": "🦊", "bear": "🐻",
    "panda_face": "🐼", "koala": "🐨", "tiger": "🐯",
    "lion": "🦁", "cow": "🐮", "pig": "🐷", "frog": "🐸",
    "octopus": "🐙", "whale": "🐳", "dolphin": "🐬",
    "fish": "🐟", "bird": "🐦", "penguin": "🐧",
    "chicken": "🐔", "duck": "🦆", "owl": "🦉",
    "bat": "🦇", "wolf": "🐺", "horse": "🐴",
    "unicorn": "🦄", "bee": "🐝", "honeybee": "🐝",
    "butterfly": "🦋", "snail": "🐌", "snake": "🐍",
    "turtle": "🐢", "dragon": "🐉", "cactus": "🌵",
    "christmas_tree": "🎄", "evergreen_tree": "🌲",
    "deciduous_tree": "🌳", "palm_tree": "🌴",
    "seedling": "🌱", "herb": "🌿", "shamrock": "☘️",
    "four_leaf_clover": "🍀", "maple_leaf": "🍁",
    "fallen_leaf": "🍂", "leaves": "🍃", "mushroom": "🍄",
    "apple": "🍎", "green_apple": "🍏", "pear": "🍐",
    "tangerine": "🍊", "lemon": "🍋", "banana": "🍌",
    "watermelon": "🍉", "grapes": "🍇", "strawberry": "🍓",
    "melon": "🍈", "cherries": "🍒", "peach": "🍑",
    "pineapple": "🍍", "coconut": "🥥", "kiwi_fruit": "🥝",
    "mango": "🥭", "avocado": "🥑", "tomato": "🍅",
    "eggplant": "🍆", "potato": "🥔", "carrot": "🥕",
    "corn": "🌽", "hot_pepper": "🌶️", "cucumber": "🥒",
    "broccoli": "🥦", "garlic": "🧄", "onion": "🧅",
    "peanuts": "🥜", "bread": "🍞", "croissant": "🥐",
    "baguette_bread": "🥖", "pretzel": "🥨", "bagel": "🥯",
    "pancakes": "🥞", "waffle": "🧇", "cheese": "🧀",
    "meat_on_bone": "🍖", "poultry_leg": "🍗",
    "bacon": "🥓", "hamburger": "🍔", "fries": "🍟",
    "pizza": "🍕", "hotdog": "🌭", "sandwich": "🥪",
    "taco": "🌮", "burrito": "🌯", "salad": "🥗",
    "popcorn": "🍿", "butter": "🧈", "salt": "🧂",
    "canned_food": "🥫", "bento": "🍱", "rice_cracker": "🍘",
    "rice_ball": "🍙", "rice": "🍚", "curry": "🍛",
    "ramen": "🍜", "spaghetti": "🍝", "sweet_potato": "🍠",
    "oden": "🍢", "sushi": "🍣", "fried_shrimp": "🍤",
    "fish_cake": "🍥", "moon_cake": "🥮", "dango": "🍡",
    "dumpling": "🥟", "fortune_cookie": "🥠",
    "takeout_box": "🥡", "icecream": "🍦", "shaved_ice": "🍧",
    "ice_cream": "🍨", "doughnut": "🍩", "cookie": "🍪",
    "birthday": "🎂", "cake": "🍰", "cupcake": "🧁",
    "pie": "🥧", "chocolate_bar": "🍫", "candy": "🍬",
    "lollipop": "🍭", "custard": "🍮", "honey_pot": "🍯",
    "baby_bottle": "🍼", "milk_glass": "🥛", "tea": "🍵",
    "sake": "🍶", "champagne": "🍾", "wine_glass": "🍷",
    "cocktail": "🍸", "tropical_drink": "🍹", "beer": "🍺",
    "beers": "🍻", "clinking_glasses": "🥂",
    "whisky": "🥃", "cup_with_straw": "🥤",
    "bubble_tea": "🧋", "beverage_box": "🧃", "mate": "🧉",
    "ice_cube": "🧊", "chopsticks": "🥢",
    "plate_with_cutlery": "🍽️", "fork_and_knife": "🍴",
    "spoon": "🥄", "hocho": "🔪", "knife": "🔪",
    "amphora": "🏺", "earth_americas": "🌎",
    "earth_asia": "🌏", "globe_with_meridians": "🌐",
    "world_map": "🗺️", "japan": "🗾", "compass": "🧭",
    "mountain": "⛰️", "volcano": "🌋", "beach_umbrella": "🏖️",
    "desert": "🏜️", "desert_island": "🏝️",
    "national_park": "🏞️", "stadium": "🏟️",
    "classical_building": "🏛️", "building_construction": "🏗️",
    "houses": "🏘️", "cityscape": "🏙️", "derelict_house": "🏚️",
    "house": "🏠", "house_with_garden": "🏡", "office": "🏢",
    "post_office": "🏣", "european_post_office": "🏤",
    "hospital": "🏥", "bank": "🏦", "hotel": "🏨",
    "love_hotel": "🏩", "convenience_store": "🏪",
    "school": "🏫", "department_store": "🏬",
    "factory": "🏭", "japanese_castle": "🏯",
    "european_castle": "🏰", "wedding": "💒",
    "tokyo_tower": "🗼", "statue_of_liberty": "🗽",
    "church": "⛪", "mosque": "🕌", "hindu_temple": "🛕",
    "synagogue": "🕍", "shinto_shrine": "⛩️", "kaaba": "🕋",
    "fountain": "⛲", "tent": "⛺", "foggy": "🌁",
    "night_with_stars": "🌃", "city_sunset": "🌇",
    "city_sunrise": "🌆", "bridge_at_night": "🌉",
    "hotsprings": "♨️", "carousel_horse": "🎠",
    "ferris_wheel": "🎡", "roller_coaster": "🎢",
    "barber": "💈", "circus_tent": "🎪",
    "performing_arts": "🎭", "art": "🎨", "slot_machine": "🎰",
    "steam_locomotive": "🚂", "railway_car": "🚃",
    "bullettrain_side": "🚄", "bullettrain_front": "🚅",
    "train2": "🚆", "metro": "🚇", "light_rail": "🚈",
    "station": "🚉", "tram": "🚊", "monorail": "🚝",
    "mountain_railway": "🚞", "train": "🚋", "bus": "🚌",
    "oncoming_bus": "🚍", "trolleybus": "🚎", "minibus": "🚐",
    "ambulance": "🚑", "fire_engine": "🚒",
    "police_car": "🚓", "oncoming_police_car": "🚔",
    "taxi": "🚕", "oncoming_taxi": "🚖", "car": "🚗",
    "red_car": "🚗", "oncoming_automobile": "🚘",
    "blue_car": "🚙", "truck": "🚚",
    "articulated_lorry": "🚛", "tractor": "🚜",
    "racing_car": "🏎️", "motorcycle": "🏍️",
    "motor_scooter": "🛵", "manual_wheelchair": "🦽",
    "motorized_wheelchair": "🦼", "auto_rickshaw": "🛺",
    "bike": "🚲", "kick_scooter": "🛴", "skateboard": "🛹",
    "busstop": "🚏", "motorway": "🛣️", "railway_track": "🛤️",
    "oil_drum": "🛢️", "fuelpump": "⛽", "rotating_light": "🚨",
    "traffic_light": "🚥", "vertical_traffic_light": "🚦",
    "stop_sign": "🛑", "construction": "🚧", "anchor": "⚓",
    "boat": "⛵", "sailboat": "⛵", "canoe": "🛶",
    "speedboat": "🚤", "passenger_ship": "🛳️",
    "ferry": "⛴️", "motor_boat": "🛥️", "ship": "🚢",
    "airplane": "✈️", "small_airplane": "🛩️",
    "flight_departure": "🛫", "flight_arrival": "🛬",
    "parachute": "🪂", "seat": "💺", "helicopter": "🚁",
    "suspension_railway": "🚟", "mountain_cableway": "🚠",
    "aerial_tramway": "🚡", "artificial_satellite": "🛰️",
    "flying_saucer": "🛸", "bellhop_bell": "🛎️",
    "luggage": "🧳", "hourglass": "⌛",
    "hourglass_flowing_sand": "⏳", "watch": "⌚",
    "alarm_clock": "⏰", "stopwatch": "⏱️",
    "timer_clock": "⏲️", "mantelpiece_clock": "🕰️",
    "clock12": "🕛", "clock1230": "🕧", "clock1": "🕐",
    "clock130": "🕜", "clock2": "🕑", "clock230": "🕝",
    "clock3": "🕒", "clock330": "🕞", "clock4": "🕓",
    "clock430": "🕟", "clock5": "🕔", "clock530": "🕠",
    "clock6": "🕕", "clock630": "🕡", "clock7": "🕖",
    "clock730": "🕢", "clock8": "🕗", "clock830": "🕣",
    "clock9": "🕘", "clock930": "🕤", "clock10": "🕙",
    "clock1030": "🕥", "clock11": "🕚", "clock1130": "🕦",
    "new_moon": "🌑", "waxing_crescent_moon": "🌒",
    "first_quarter_moon": "🌓", "moon_face": "🌔",
    "full_moon": "🌕", "waning_gibbous_moon": "🌖",
    "last_quarter_moon": "🌗", "waning_crescent_moon": "🌘",
    "crescent_moon": "🌙", "new_moon_with_face": "🌚",
    "first_quarter_moon_with_face": "🌛",
    "last_quarter_moon_with_face": "🌜",
    "thermometer": "🌡️", "sun_with_face": "🌞",
    "full_moon_with_face": "🌝", "ringed_planet": "🪐",
    "cloud": "☁️", "partly_sunny": "⛅",
    "thunder_cloud_and_rain": "⛈️",
    "sun_behind_small_cloud": "🌤️",
    "sun_behind_large_cloud": "🌥️",
    "sun_behind_rain_cloud": "🌦️", "rain_cloud": "🌧️",
    "snow_cloud": "🌨️", "lightning": "🌩️", "tornado": "🌪️",
    "fog": "🌫️", "wind_face": "🌬️", "cyclone": "🌀",
    "rainbow": "🌈", "closed_umbrella": "🌂",
    "umbrella": "☂️", "umbrella_with_rain_drops": "☔",
    "beach_umbrella_2": "⛱️", "snowman": "⛄",
    "snowman_with_snow": "☃️", "comet": "☄️",
    "droplet": "💧", "ocean": "🌊",
    "jack_o_lantern": "🎃", "fireworks": "🎆",
    "sparkler": "🎇", "firecracker": "🧨",
    "balloon": "🎈", "confetti_ball": "🎊",
    "tanabata_tree": "🎋", "bamboo": "🎍", "dolls": "🎎",
    "flags": "🎏", "wind_chime": "🎐", "rice_scene": "🎑",
    "red_envelope": "🧧", "ribbon": "🎀", "gift": "🎁",
    "reminder_ribbon": "🎗️", "tickets": "🎟️",
    "ticket": "🎫", "medal_military": "🎖️", "trophy": "🏆",
    "medal_sports": "🏅", "1st_place_medal": "🥇",
    "2nd_place_medal": "🥈", "3rd_place_medal": "🥉",
    "soccer": "⚽", "baseball": "⚾", "softball": "🥎",
    "basketball": "🏀", "volleyball": "🏐",
    "american_football": "🏈", "rugby_football": "🏉",
    "tennis": "🎾", "flying_disc": "🥏", "bowling": "🎳",
    "cricket_game": "🏏", "field_hockey": "🏑",
    "ice_hockey": "🏒", "lacrosse": "🥍",
    "ping_pong": "🏓", "badminton": "🏸", "boxing_glove": "🥊",
    "martial_arts_uniform": "🥋", "goal_net": "🥅",
    "golf": "⛳", "ice_skate": "⛸️", "fishing_pole_and_fish": "🎣",
    "diving_mask": "🤿", "running_shirt_with_sash": "🎽",
    "ski": "🎿", "sled": "🛷", "curling_stone": "🥌",
    "dart": "🎯", "yo_yo": "🪀", "kite": "🪁",
    "8ball": "🎱", "crystal_ball": "🔮", "nazar_amulet": "🧿",
    "video_game": "🎮", "joystick": "🕹️", "game_die": "🎲",
    "jigsaw": "🧩", "teddy_bear": "🧸", "spades": "♠️",
    "hearts": "♥️", "diamonds": "♦️", "clubs": "♣️",
    "chess_pawn": "♟️", "black_joker": "🃏",
    "mahjong": "🀄", "flower_playing_cards": "🎴",
    "mute": "🔇", "speaker": "🔈", "sound": "🔉",
    "loud_sound": "🔊", "loudspeaker": "📢", "mega": "📣",
    "postal_horn": "📯", "bell": "🔔", "no_bell": "🔕",
    "musical_score": "🎼", "musical_note": "🎵",
    "notes": "🎶", "studio_microphone": "🎙️",
    "level_slider": "🎚️", "control_knobs": "🎛️",
    "microphone": "🎤", "headphones": "🎧", "radio": "📻",
    "saxophone": "🎷", "accordion_2": "🪗", "guitar": "🎸",
    "musical_keyboard": "🎹", "trumpet": "🎺",
    "violin": "🎻", "banjo": "🪕", "drum": "🥁",
    "iphone": "📱", "calling": "📲", "phone": "☎️",
    "telephone": "☎️", "telephone_receiver": "📞",
    "pager": "📟", "fax": "📠", "battery": "🔋",
    "electric_plug": "🔌", "computer": "💻",
    "desktop_computer": "🖥️", "printer": "🖨️",
    "keyboard": "⌨️", "computer_mouse": "🖱️",
    "trackball": "🖲️", "minidisc": "💽", "floppy_disk": "💾",
    "cd": "💿", "dvd": "📀", "abacus_2": "🧮",
    "movie_camera": "🎥", "film_strip": "🎞️",
    "film_projector": "📽️", "clapper": "🎬", "tv": "📺",
    "camera": "📷", "camera_flash": "📸",
    "video_camera": "📹", "vhs": "📼", "candle": "🕯️",
    "flashlight": "🔦", "izakaya_lantern": "🏮",
    "lantern": "🏮", "diya_lamp": "🪔",
    "notebook_with_decorative_cover": "📔",
    "closed_book": "📕", "books": "📚", "notebook": "📓",
    "ledger": "📒", "page_with_curl": "📃", "scroll": "📜",
    "page_facing_up": "📄", "newspaper": "📰",
    "newspaper_roll": "🗞️", "bookmark_tabs": "📑",
    "bookmark": "🔖", "label": "🏷️", "moneybag": "💰",
    "coin": "🪙", "yen": "💴", "dollar": "💵", "euro": "💶",
    "pound": "💷", "money_with_wings": "💸",
    "credit_card": "💳", "receipt": "🧾", "chart": "💹",
    "email": "✉️", "e-mail": "📧", "incoming_envelope": "📨",
    "envelope_with_arrow": "📩", "outbox_tray": "📤",
    "inbox_tray": "📥", "envelope": "✉️",
    "love_letter": "💌", "postbox": "📮", "mailbox": "📫",
    "mailbox_closed": "📪", "mailbox_with_mail": "📬",
    "mailbox_with_no_mail": "📭", "ballot_box": "🗳️",
    "pencil2": "✏️", "black_nib": "✒️",
    "fountain_pen": "🖋️", "pen": "🖊️", "paintbrush": "🖌️",
    "crayon": "🖍️", "pencil": "📝", "briefcase": "💼",
    "file_folder": "📁", "open_file_folder": "📂",
    "card_index_dividers": "🗂️", "date": "📅",
    "card_index": "📇", "chart_with_upwards_trend": "📈",
    "chart_with_downwards_trend": "📉", "bar_chart": "📊",
    "clipboard": "📋", "pushpin": "📌", "round_pushpin": "📍",
    "paperclip": "📎", "paperclips": "🖇️",
    "straight_ruler": "📏", "triangular_ruler": "📐",
    "scissors": "✂️", "card_file_box": "🗃️",
    "file_cabinet": "🗄️", "wastebasket": "🗑️",
    "old_key": "🗝️", "lock_2": "🔒", "axe": "🪓",
    "nut_and_bolt": "🔩", "tools": "🛠️", "brick": "🧱",
    "magnet": "🧲", "ladder": "🪜", "alembic": "⚗️",
    "test_tube": "🧪", "petri_dish": "🧫", "dna": "🧬",
    "microscope": "🔬", "telescope": "🔭",
    "satellite": "📡", "syringe": "💉", "drop_of_blood": "🩸",
    "pill": "💊", "adhesive_bandage_2": "🩹",
    "stethoscope": "🩺", "door": "🚪", "elevator": "🛗",
    "mirror": "🪞", "window": "🪟", "bed": "🛏️",
    "couch_and_lamp": "🛋️", "chair": "🪑", "toilet": "🚽",
    "plunger": "🪠", "shower": "🚿", "bathtub": "🛁",
    "mouse_trap": "🪤", "razor": "🪒", "lotion_bottle": "🧴",
    "safety_pin": "🧷", "broom": "🧹", "basket": "🧺",
    "roll_of_paper": "🧻", "bucket": "🪣", "soap": "🧼",
    "bubbles": "🫧", "toothbrush": "🪥", "sponge": "🧽",
    "fire_extinguisher": "🧯", "shopping_cart": "🛒",
    "atm": "🏧", "put_litter_in_its_place": "🚮",
    "potable_water": "🚰", "wheelchair": "♿",
    "mens": "🚹", "womens": "🚺", "restroom": "🚻",
    "baby_symbol": "🚼", "wc": "🚾", "passport_control": "🛂",
    "customs": "🛃", "baggage_claim": "🛄",
    "left_luggage": "🛅", "children_crossing": "🚸",
    "no_entry": "⛔", "no_entry_sign": "🚫",
    "no_bicycles": "🚳", "no_smoking": "🚭",
    "do_not_litter": "🚯", "non-potable_water": "🚱",
    "no_pedestrians": "🚷", "no_mobile_phones": "📵",
    "underage": "🔞", "radioactive": "☢️",
    "biohazard": "☣️", "arrow_up": "⬆️",
    "arrow_upper_right": "↗️", "arrow_right": "➡️",
    "arrow_lower_right": "↘️", "arrow_down": "⬇️",
    "arrow_lower_left": "↙️", "arrow_left": "⬅️",
    "arrow_upper_left": "↖️", "arrow_up_down": "↕️",
    "left_right_arrow": "↔️", "leftwards_arrow_with_hook": "↩️",
    "arrow_right_hook": "↪️", "arrow_heading_up": "⤴️",
    "arrow_heading_down": "⤵️", "hash_2": "#️⃣",
    "arrow_forward": "▶️", "fast_forward": "⏩",
    "next_track_button": "⏭️", "play_or_pause_button": "⏯️",
    "arrow_backward": "◀️", "rewind": "⏪",
    "previous_track_button": "⏮️", "arrow_up_small": "🔼",
    "arrow_double_up": "⏫", "arrow_down_small": "🔽",
    "arrow_double_down": "⏬", "pause_button": "⏸️",
    "stop_button": "⏹️", "record_button": "⏺️",
    "eject_button": "⏏️", "cinema": "🎦",
    "low_brightness": "🔅", "high_brightness": "🔆",
    "signal_strength": "📶", "vibration_mode": "📳",
    "mobile_phone_off": "📴", "female_sign": "♀️",
    "male_sign": "♂️", "transgender_symbol": "⚧️",
    "medical_symbol": "⚕️", "recycle": "♻️",
    "fleur_de_lis": "⚜️", "trident": "🔱",
    "name_badge": "📛", "beginner": "🔰", "o": "⭕",
    "white_check_mark_2": "✅", "check": "✔️",
    "heavy_check_mark_2": "✔️", "x_2": "❌",
    "cross_mark": "❌", "negative_squared_cross_mark_2": "❎",
    "heavy_multiplication_x": "✖️", "plus": "➕",
    "minus": "➖", "divide": "➗", "infinity": "♾️",
    "dollar_sign": "💲", "currency_exchange": "💱",
    "aries": "♈", "taurus": "♉", "gemini": "♊",
    "cancer": "♋", "leo": "♌", "virgo": "♍",
    "libra": "♎", "scorpius": "♏", "sagittarius": "♐",
    "capricorn": "♑", "aquarius": "♒", "pisces": "♓",
    "ophiuchus": "⛎", "shuffle_tracks_button": "🔀",
    "repeat": "🔁", "repeat_one": "🔂",
    "arrow_right_2": "▶️", "twisted_rightwards_arrows": "🔀",
    "back": "🔙", "end": "🔚", "on": "🔛", "soon": "🔜",
    "top": "🔝", "place_of_worship": "🛐", "atom_symbol": "⚛️",
    "om": "🕉️", "star_of_david": "✡️",
    "wheel_of_dharma": "☸️", "yin_yang": "☯️",
    "orthodox_cross": "☦️", "latin_cross": "✝️",
    "star_and_crescent": "☪️", "peace_symbol": "☮️",
    "menorah": "🕎", "six_pointed_star": "🔯",
    "aries_2": "♈",
}


def shortcode(unicode_name: str) -> str:
    name = unicode_name.lower().replace("#", " hash ")
    name = name.replace("*", " asterisk ")
    return re.sub(r"[^a-z0-9]+", "_", name).strip("_")


def load_table(src: Path):
    table = {}
    glyphs = set()
    for line in src.read_text(encoding="utf-8").splitlines():
        m = re.match(
            r"^([0-9A-F ]+);\s*(\S+)\s+#\s*\S+\s+E[\d.]+\s+(.*)$",
            line)
        if not m or m.group(2) not in ("fully-qualified",
                                       "component"):
            continue
        glyph = "".join(chr(int(cp, 16))
                        for cp in m.group(1).split())
        glyphs.add(glyph)
        name = shortcode(m.group(3).strip())
        assert name not in table, f"shortcode collision {name}"
        table[name] = glyph
    return table, glyphs


ALPHABET = ("0123456789"
            "abcdefghijklmnopqrstuvwxyz"
            "ABCDEFGHIJKLMNOPQRSTUVWXYZ")


def encode_offsets(offsets):
    out = []
    for off in offsets:
        assert off < 62 ** 3, off
        out.append(ALPHABET[off // 3844]
                   + ALPHABET[(off // 62) % 62]
                   + ALPHABET[off % 62])
    return "".join(out)


def yev_string_fn(name, data, comment):
    chunks = [data[i:i + 3000] for i in range(0, len(data), 3000)]
    lines = [comment, f"fn {name}() -> String {{"]
    for i, chunk in enumerate(chunks):
        esc = (chunk.replace("\\", "\\\\").replace('"', '\\"')
               .replace("\n", "\\n"))
        prefix = "    return " if i == 0 else "        + "
        suffix = ";" if i == len(chunks) - 1 else ""
        lines.append(f'{prefix}"{esc}"{suffix}')
    lines.append("}")
    return "\n".join(lines)


LOOKUP = '''
fn md_emoji_offset(table: &String, i: Int) -> Int {
    var value = 0;
    var k = 0;
    while k < 3 {
        let b = table.byte_at(i * 3 + k);
        var digit = 0;
        if b >= 48 && b <= 57 {
            digit = b - 48;
        } else if b >= 97 && b <= 122 {
            digit = b - 97 + 10;
        } else {
            digit = b - 65 + 36;
        }
        value = value * 62 + digit;
        k = k + 1;
    }
    return value;
}

fn md_emoji_cmp(a: &String, b: &String) -> Int {
    var i = 0;
    while i < a.len() && i < b.len() {
        if a.byte_at(i) != b.byte_at(i) {
            return a.byte_at(i) - b.byte_at(i);
        }
        i = i + 1;
    }
    return a.len() - b.len();
}

// Emoji shortcodes: every Unicode 15.1 fully-qualified and
// component emoji under its snake_case Unicode name, plus
// the GitHub-style alias layer in
// scripts/gen_markdown_emoji.py (which regenerates the
// packed table below). Unknown names -- including GitHub
// custom image emoji, which have no Unicode glyph -- stay
// literal.
fn md_emoji(name: &String) -> String {
    let names = md_emoji_names();
    let name_offsets = md_emoji_name_offsets();
    var lo = 0;
    var hi = md_emoji_count();
    while lo < hi {
        let mid = (lo + hi) / 2;
        let start = md_emoji_offset(&name_offsets, mid);
        let end = md_emoji_offset(&name_offsets, mid + 1) - 1;
        let entry = names.slice(start, end);
        let order = md_emoji_cmp(&entry, name);
        if order == 0 {
            let glyphs = md_emoji_glyphs();
            let glyph_offsets = md_emoji_glyph_offsets();
            let gstart = md_emoji_offset(&glyph_offsets, mid);
            let gend = md_emoji_offset(&glyph_offsets, mid + 1) - 1;
            return glyphs.slice(gstart, gend);
        } else if order < 0 {
            lo = mid + 1;
        } else {
            hi = mid;
        }
    }
    return "";
}
'''


def main():
    src = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(DEFAULT_SRC)
    table, glyphs = load_table(src)
    base = len(table)
    for alias, glyph in ALIASES.items():
        # The alias glyph must be a real RGI emoji, up to a
        # variation selector; this catches curation typos.
        ok = (glyph in glyphs or glyph + "\ufe0f" in glyphs
              or glyph.replace("\ufe0f", "") in glyphs)
        assert ok, f"alias {alias} glyph {glyph!r} not RGI"
        if alias in table and table[alias] != glyph:
            # Existing/alias behaviour wins over the Unicode
            # name only for the preserved subset names; any
            # other collision keeps the Unicode glyph.
            preserved = {"moon", "heavy_check_mark", "book",
                         "sun", "star"}
            if alias not in preserved:
                continue
        table[alias] = glyph
    # Hyphenated flag forms (:flag-us:) for country codes.
    for alias in list(ALIASES):
        if len(alias) == 2 and alias.isalpha():
            table.setdefault(f"flag-{alias}", ALIASES[alias])
    entries = sorted(table.items())
    names = "".join(name + "\n" for name, _ in entries)
    glyph_str = "".join(glyph + "\n" for _, glyph in entries)
    name_offsets = [0]
    for name, _ in entries:
        name_offsets.append(name_offsets[-1] + len(name) + 1)
    glyph_offsets = [0]
    for _, glyph in entries:
        glyph_offsets.append(
            glyph_offsets[-1] + len(glyph.encode()) + 1)
    generated = "\n\n".join([
        f"fn md_emoji_count() -> Int {{\n"
        f"    return {len(entries)};\n}}",
        yev_string_fn(
            "md_emoji_names", names,
            "// Sorted shortcode names, newline-separated."),
        yev_string_fn(
            "md_emoji_name_offsets",
            encode_offsets(name_offsets),
            "// Base-62 3-char start offsets into the names."),
        yev_string_fn(
            "md_emoji_glyphs", glyph_str,
            "// Glyphs in the same order, newline-separated."),
        yev_string_fn(
            "md_emoji_glyph_offsets",
            encode_offsets(glyph_offsets),
            "// Base-62 3-char start offsets into the glyphs."),
    ])
    md = ROOT / "std" / "markdown.yev"
    text = md.read_text(encoding="utf-8")
    begin = "// BEGIN GENERATED EMOJI TABLE"
    end = "// END GENERATED EMOJI TABLE"
    assert begin in text and end in text, "markers missing"
    head, rest = text.split(begin, 1)
    _, tail = rest.split(end, 1)
    text = (head + begin + "\n" + generated + "\n" + end + tail)
    md.write_text(text, encoding="utf-8")
    print(f"emoji table: {base} unicode + aliases = "
          f"{len(entries)} shortcodes")


if __name__ == "__main__":
    main()
