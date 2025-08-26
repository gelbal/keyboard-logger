import time
import json
from datetime import datetime, date
from pathlib import Path
from collections import defaultdict
import threading
import signal
import sys
import schedule
import re

from pynput import keyboard
from pynput.keyboard import Key, KeyCode


class KeyboardLogger:
    def __init__(self, log_dir="logs"):
        self.log_dir = Path(log_dir)
        self.log_dir.mkdir(exist_ok=True)

        self.pressed_keys = set()
        self.active_modifiers = set()
        self.recently_used_in_combo = set()
        self.key_combinations = defaultdict(int)
        self.single_keys = defaultdict(int)

        self.text_buffer = ""
        self.last_text_time = time.time()
        self.text_edit_session_active = False
        self.text_timeout = 3.0
        self.special_keys = {
            Key.tab, Key.alt_l, Key.alt_r, Key.cmd_l, Key.cmd_r, Key.ctrl_l, Key.ctrl_r,
            Key.shift_l, Key.shift_r, Key.esc, Key.enter, Key.backspace, Key.delete,
            Key.up, Key.down, Key.left, Key.right, Key.home, Key.end, Key.page_up, Key.page_down,
            Key.caps_lock,
            Key.f1, Key.f2, Key.f3, Key.f4, Key.f5, Key.f6, Key.f7, Key.f8,
            Key.f9, Key.f10, Key.f11, Key.f12, Key.f13, Key.f14, Key.f15,
            Key.f16, Key.f17, Key.f18, Key.f19, Key.f20,
            Key.media_play_pause, Key.media_volume_mute, Key.media_volume_down,
            Key.media_volume_up, Key.media_previous, Key.media_next
        }

        try:
            brightness_keys = [KeyCode.from_vk(107), KeyCode.from_vk(113)]
            self.special_keys.update(brightness_keys)
        except:
            pass

        self.tilde_key = KeyCode.from_char('`')
        self.running = True
        self.last_summary_date = None
        # Generate daily summary every 2 hours instead of once at 23:59
        schedule.every(2).hours.do(self.generate_daily_summary_job)

    def is_alphanumeric_or_punctuation(self, key):
        if hasattr(key, 'char') and key.char:
            return key.char.isprintable() and key != self.tilde_key
        return False

    def get_key_name(self, key):
        if hasattr(key, 'char') and key.char:
            return 'tilde' if key == self.tilde_key else key.char
        elif hasattr(key, 'name'):
            name = key.name
            modifier_map = {
                'cmd_l': 'cmd', 'cmd_r': 'cmd',
                'ctrl_l': 'ctrl', 'ctrl_r': 'ctrl',
                'alt_l': 'alt', 'alt_r': 'alt',
                'shift_l': 'shift', 'shift_r': 'shift'
            }
            return modifier_map.get(name, name)
        return str(key)

    def is_modifier_key(self, key):
        return key in {Key.cmd_l, Key.cmd_r, Key.ctrl_l, Key.ctrl_r, Key.alt_l, Key.alt_r, Key.shift_l, Key.shift_r}

    def get_key_sort_order(self, key_name):
        """Define the order priority for keys in combinations"""
        # Lower numbers come first
        order_map = {
            # Modifier keys first
            'cmd': 1,
            'ctrl': 2,
            'shift': 3,
            'alt': 4,
            # Arrow keys
            'up': 10,
            'down': 11,
            'left': 12,
            'right': 13,
            # Special navigation
            'home': 15,
            'end': 16,
            'page_up': 17,
            'page_down': 18,
            # Function keys
            'tab': 20,
            'enter': 21,
            'esc': 22,
            'backspace': 23,
            'delete': 24,
            'space': 25,
            'caps_lock': 26,
            # F-keys
            'f1': 30, 'f2': 31, 'f3': 32, 'f4': 33, 'f5': 34, 'f6': 35,
            'f7': 36, 'f8': 37, 'f9': 38, 'f10': 39, 'f11': 40, 'f12': 41,
            'f13': 42, 'f14': 43, 'f15': 44, 'f16': 45, 'f17': 46, 'f18': 47,
            'f19': 48, 'f20': 49,
            # Media keys
            'media_play_pause': 50,
            'media_volume_up': 51,
            'media_volume_down': 52,
            'media_volume_mute': 53,
            'media_previous': 54,
            'media_next': 55,
            'tilde': 60,
        }
        
        # If key is in the map, use its order
        if key_name in order_map:
            return order_map[key_name]
        
        # Numbers come after special keys
        if key_name.isdigit():
            return 100 + int(key_name)
        
        # Letters come last, sorted alphabetically
        if len(key_name) == 1 and key_name.isalpha():
            return 200 + ord(key_name.lower())
        
        # Everything else
        return 1000

    def format_combination(self, keys):
        key_names = [self.get_key_name(key) for key in keys]
        # Sort keys using our deterministic ordering
        sorted_names = sorted(key_names, key=self.get_key_sort_order)
        return '+'.join(sorted_names)

    def normalize_key_combination(self, combo_string):
        """Normalize an existing key combination string to use consistent ordering"""
        if not combo_string or '+' not in combo_string:
            return combo_string
        
        # Split the combination and sort using our deterministic ordering
        key_names = [key.strip() for key in combo_string.split('+')]
        sorted_names = sorted(key_names, key=self.get_key_sort_order)
        return '+'.join(sorted_names)

    def is_text_editing_key(self, key):
        return key in {Key.backspace, Key.delete, Key.left, Key.right,
                      Key.up, Key.down, Key.home, Key.end}

    def handle_text_editing(self, key):
        current_time = time.time()

        if current_time - self.last_text_time > self.text_timeout:
            if self.text_edit_session_active and self.text_buffer.strip():
                self.log_event("text_session", {"content": self.text_buffer.strip()})
                self.text_buffer = ""
            self.text_edit_session_active = False

        is_text_key = self.is_alphanumeric_or_punctuation(key) or key == Key.space
        is_edit_key = self.is_text_editing_key(key)

        if is_text_key or is_edit_key:
            if not self.text_edit_session_active:
                self.text_edit_session_active = True
                self.text_buffer = ""

            if hasattr(key, 'char') and key.char:
                self.text_buffer += key.char
            elif key == Key.space:
                self.text_buffer += " "
            elif key == Key.enter:
                self.text_buffer += "\\n"
            elif key == Key.tab:
                self.text_buffer += "\\t"
            elif key == Key.backspace and self.text_buffer:
                self.text_buffer = self.text_buffer[:-1]
            elif self.is_text_editing_key(key):
                nav_map = {
                    Key.left: "←", Key.right: "→", Key.up: "↑", Key.down: "↓",
                    Key.home: "⌘←", Key.end: "⌘→"
                }
                if key in nav_map:
                    self.text_buffer += f"[{nav_map[key]}]"

            self.last_text_time = current_time
            return True
        return False

    def log_event(self, event_type, details=None):
        log_file = self.log_dir / f"keyboard_log_{date.today().isoformat()}.txt"
        event = {
            "timestamp": datetime.now().isoformat(),
            "type": event_type,
            "details": details
        }
        with open(log_file, "a") as f:
            f.write(json.dumps(event) + "\n")

    def on_press(self, key):
        if not self.running:
            return False

        self.pressed_keys.add(key)

        if self.is_modifier_key(key):
            self.active_modifiers.add(key)
            return

        if self.active_modifiers:
            combo_keys = self.active_modifiers.union({key})
            combo = self.format_combination(combo_keys)
            self.key_combinations[combo] += 1
            self.log_event("key_combination", {"combination": combo})
            self.recently_used_in_combo.update(combo_keys)
            return

        if self.handle_text_editing(key):
            return

        if key in self.special_keys or key == self.tilde_key:
            key_name = self.get_key_name(key)
            self.single_keys[key_name] += 1
            self.log_event("special_key", {"key": key_name})

    def on_release(self, key):
        if not self.running:
            return False

        self.pressed_keys.discard(key)

        if self.is_modifier_key(key):
            self.active_modifiers.discard(key)
            if (not self.active_modifiers and len(self.pressed_keys) == 0 and
                key not in self.recently_used_in_combo):
                key_name = self.get_key_name(key)
                self.single_keys[key_name] += 1
                self.log_event("special_key", {"key": key_name})
            self.recently_used_in_combo.discard(key)

        if key == Key.esc:
            print("\nESC pressed. Use Ctrl+C to stop the logger.")

    def start_logging(self):
        print("Starting keyboard logger...")
        print("Press Ctrl+C to stop logging")
        print(f"Logs will be saved to: {self.log_dir.absolute()}")
        print("📊 Daily summaries will be automatically generated every 2 hours")

        # Set up signal handler for graceful shutdown
        def signal_handler(signum, frame):
            print("\nShutting down keyboard logger...")
            self.running = False
            # Save any remaining text session
            if self.text_edit_session_active and self.text_buffer.strip():
                self.log_event("text_session", {"content": self.text_buffer.strip()})
            self.save_daily_summary()
            self.generate_overall_summary()
            sys.exit(0)

        signal.signal(signal.SIGINT, signal_handler)

        # Start scheduler thread for daily summaries
        def scheduler_thread():
            while self.running:
                schedule.run_pending()
                time.sleep(1)

        scheduler = threading.Thread(target=scheduler_thread, daemon=True)
        scheduler.start()

        # Generate any missing daily summaries on startup
        self.generate_missing_summaries()

        # Start the listener
        with keyboard.Listener(
            on_press=self.on_press,
            on_release=self.on_release
        ) as listener:
            try:
                listener.join()
            except KeyboardInterrupt:
                pass

        # Save any remaining text session
        if self.text_edit_session_active and self.text_buffer.strip():
            self.log_event("text_session", {"content": self.text_buffer.strip()})
        self.save_daily_summary()
        self.generate_overall_summary()

    def get_readable_key_name(self, key_name):
        """Convert technical key names to human-readable format"""
        readable_names = {
            'media_play_pause': 'Play/Pause',
            'media_volume_up': 'Volume Up',
            'media_volume_down': 'Volume Down',
            'media_volume_mute': 'Volume Mute',
            'media_previous': 'Previous Track',
            'media_next': 'Next Track',
            'caps_lock': 'Caps Lock',
            'page_up': 'Page Up',
            'page_down': 'Page Down',
            'backspace': 'Backspace',
            'delete': 'Delete',
            'enter': 'Enter',
            'tab': 'Tab',
            'esc': 'Escape',
            'up': 'Arrow Up',
            'down': 'Arrow Down',
            'left': 'Arrow Left',
            'right': 'Arrow Right',
            'home': 'Home',
            'end': 'End',
            'cmd': 'Command',
            'ctrl': 'Control',
            'alt': 'Option',
            'shift': 'Shift',
            'tilde': 'Tilde (~)'
        }
        return readable_names.get(key_name, key_name)


    def analyze_daily_logs_for_date(self, target_date):
        log_file = self.log_dir / f"keyboard_log_{target_date}.txt"

        key_combinations = defaultdict(int)
        single_keys = defaultdict(int)
        nav_counts = defaultdict(int)

        if log_file.exists():
            with open(log_file, "r") as f:
                for line in f:
                    try:
                        event = json.loads(line.strip())
                        event_type = event.get("type")

                        if event_type == "key_combination":
                            combo = event.get("details", {}).get("combination", "")
                            if combo:
                                # Normalize the combination to ensure consistent ordering
                                normalized_combo = self.normalize_key_combination(combo)
                                key_combinations[normalized_combo] += 1

                        elif event_type == "special_key":
                            key = event.get("details", {}).get("key", "")
                            if key:
                                single_keys[key] += 1

                        elif event_type == "text_session":
                            content = event.get("details", {}).get("content", "")
                            if content:
                                # Count Unicode arrows in text content
                                nav_counts["Arrow Up"] += content.count("↑")
                                nav_counts["Arrow Down"] += content.count("↓")
                                nav_counts["Arrow Left"] += content.count("←")
                                nav_counts["Arrow Right"] += content.count("→")
                                nav_counts["Home"] += content.count("⌘←")
                                nav_counts["End"] += content.count("⌘→")
                    except:
                        continue

        return key_combinations, single_keys, nav_counts

    def analyze_daily_logs(self):
        today = date.today().isoformat()
        return self.analyze_daily_logs_for_date(today)

    def analyze_phrases_from_text_sessions_for_date(self, target_date):
        log_file = self.log_dir / f"keyboard_log_{target_date}.txt"

        all_text = []
        phrase_counts = defaultdict(int)

        if log_file.exists():
            with open(log_file, "r") as f:
                for line in f:
                    try:
                        event = json.loads(line.strip())
                        if event.get("type") == "text_session":
                            content = event.get("details", {}).get("content", "")
                            if content:
                                cleaned = re.sub(r'\[[\u2190\u2191\u2192\u2193⌘←⌘→]+\]', ' ', content)
                                cleaned = re.sub(r'\\[nt]', ' ', cleaned)  # Remove \n and \t
                                cleaned = re.sub(r'\s+', ' ', cleaned).strip()
                                if cleaned and len(cleaned) > 2:
                                    all_text.append(cleaned.lower())
                    except:
                        continue

        if not all_text:
            return phrase_counts

        combined_text = ' '.join(all_text)
        words = combined_text.split()

        for phrase_len in range(2, 6):
            for i in range(len(words) - phrase_len + 1):
                phrase = ' '.join(words[i:i + phrase_len])
                if len(phrase) > 4:
                    phrase_counts[phrase] += 1

        meaningful_phrases = {phrase: count for phrase, count in phrase_counts.items() if count > 1}

        return meaningful_phrases

    def analyze_phrases_from_text_sessions(self):
        today = date.today().isoformat()
        return self.analyze_phrases_from_text_sessions_for_date(today)

    def is_capitalization_combo(self, combo):
        parts = combo.split('+')
        if len(parts) == 2:
            return ((parts[0].strip() == 'shift' and len(parts[1].strip()) == 1 and parts[1].strip().isalpha()) or
                    (parts[1].strip() == 'shift' and len(parts[0].strip()) == 1 and parts[0].strip().isalpha()))
        return False

    def generate_daily_summary_job(self):
        today = date.today().isoformat()
        # Always try to regenerate the summary for today to include latest data
        self.save_daily_summary_for_date(today)
        self.last_summary_date = today
        print(f"✅ Daily summary updated for {today}")
        
        # Also update the overall summary
        self.generate_overall_summary()

    def generate_missing_summaries(self):
        log_files = list(self.log_dir.glob("keyboard_log_*.txt"))
        for log_file in log_files:
            filename = log_file.stem
            if filename.startswith("keyboard_log_"):
                date_str = filename.replace("keyboard_log_", "")
                summary_file = self.log_dir / f"daily_summary_{date_str}.txt"
                if not summary_file.exists():
                    print(f"📊 Generating missing summary for {date_str}...")
                    self.save_daily_summary_for_date(date_str)

    def save_daily_summary_for_date(self, target_date):
        summary_file = self.log_dir / f"daily_summary_{target_date}.txt"
        # Always regenerate the summary to include the latest data
        key_combinations, single_keys, nav_counts = self.analyze_daily_logs_for_date(target_date)
        phrases = self.analyze_phrases_from_text_sessions_for_date(target_date)

        with open(summary_file, "w") as f:
            f.write(f"📊 KEYBOARD USAGE SUMMARY - {target_date}\n")
            f.write(f"Generated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n")
            f.write("=" * 60 + "\n\n")

            # 1. TOP KEY COMBINATIONS
            f.write("🔗 TOP KEY COMBINATIONS\n")
            f.write("-" * 25 + "\n")
            if key_combinations:
                for i, (combo, count) in enumerate(sorted(key_combinations.items(),
                                         key=lambda x: x[1], reverse=True)[:50], 1):
                    readable_combo = combo.replace('+', ' + ')  # Add spaces around +
                    f.write(f"{i:2d}. {readable_combo:<25} {count:>4} times\n")
            else:
                f.write("    No key combinations recorded\n")

            # 2. TOP NON-CAPITALIZATION KEY COMBINATIONS
            f.write(f"\n🚫 TOP NON-CAPITALIZATION KEY COMBINATIONS\n")
            f.write("-" * 42 + "\n")
            non_cap_combinations = {combo: count for combo, count in key_combinations.items()
                                  if not self.is_capitalization_combo(combo)}

            if non_cap_combinations:
                for i, (combo, count) in enumerate(sorted(non_cap_combinations.items(),
                                         key=lambda x: x[1], reverse=True)[:30], 1):
                    readable_combo = combo.replace('+', ' + ')  # Add spaces around +
                    f.write(f"{i:2d}. {readable_combo:<25} {count:>4} times\n")
            else:
                f.write("    No non-capitalization key combinations recorded\n")

            # 3. TOP SPECIAL KEYS (non-alphabetical, non-number)
            f.write(f"\n⌨️  TOP SPECIAL KEYS\n")
            f.write("-" * 20 + "\n")
            special_keys = {k: v for k, v in single_keys.items()
                          if not (len(k) == 1 and (k.isalpha() or k.isdigit()))}

            # Add navigation counts
            for nav_key, count in nav_counts.items():
                if count > 0:
                    special_keys[nav_key] = special_keys.get(nav_key, 0) + count

            if special_keys:
                for i, (key, count) in enumerate(sorted(special_keys.items(),
                                       key=lambda x: x[1], reverse=True)[:20], 1):
                    readable_key = self.get_readable_key_name(key)
                    f.write(f"{i:2d}. {readable_key:<25} {count:>4} times\n")
            else:
                f.write("    No special keys recorded\n")

            # 4. TOP COMMON PHRASES
            f.write(f"\n💬 TOP COMMON PHRASES\n")
            f.write("-" * 22 + "\n")
            if phrases:
                for i, (phrase, count) in enumerate(sorted(phrases.items(),
                                       key=lambda x: x[1], reverse=True)[:15], 1):
                    f.write(f"{i:2d}. \"{phrase}\"{'.' * (35 - len(phrase))} {count:>2} times\n")
            else:
                f.write("    No common phrases found\n")

            # SUMMARY STATISTICS
            total_combos = sum(key_combinations.values())
            total_keys = sum(single_keys.values()) + sum(nav_counts.values())

            f.write(f"\n📈 SUMMARY STATISTICS\n")
            f.write("-" * 20 + "\n")
            f.write(f"Total key combinations pressed: {total_combos:,}\n")
            f.write(f"Total individual keys pressed:  {total_keys:,}\n")
            f.write(f"Unique combinations used:       {len(key_combinations):,}\n")
            f.write(f"Unique individual keys used:    {len(single_keys):,}\n")
            f.write(f"Total keyboard interactions:    {total_combos + total_keys:,}\n")

    def save_daily_summary(self):
        today = date.today().isoformat()
        self.save_daily_summary_for_date(today)

    def generate_overall_summary(self):
        """Generate an overall summary combining stats from all daily logs"""
        log_files = list(self.log_dir.glob("keyboard_log_*.txt"))
        if not log_files:
            print("No log files found for overall summary")
            return

        overall_key_combinations = defaultdict(int)
        overall_single_keys = defaultdict(int)
        overall_nav_counts = defaultdict(int)
        overall_phrases = defaultdict(int)
        
        dates_processed = []
        
        # Aggregate data from all daily logs
        for log_file in sorted(log_files):
            filename = log_file.stem
            if filename.startswith("keyboard_log_"):
                date_str = filename.replace("keyboard_log_", "")
                dates_processed.append(date_str)
                
                key_combinations, single_keys, nav_counts = self.analyze_daily_logs_for_date(date_str)
                phrases = self.analyze_phrases_from_text_sessions_for_date(date_str)
                
                # Aggregate key combinations
                for combo, count in key_combinations.items():
                    overall_key_combinations[combo] += count
                
                # Aggregate single keys
                for key, count in single_keys.items():
                    overall_single_keys[key] += count
                
                # Aggregate navigation counts
                for nav_key, count in nav_counts.items():
                    overall_nav_counts[nav_key] += count
                
                # Aggregate phrases
                for phrase, count in phrases.items():
                    overall_phrases[phrase] += count

        # Generate overall summary file
        summary_file = self.log_dir / "overall_summary.txt"
        
        with open(summary_file, "w") as f:
            f.write("📊 OVERALL KEYBOARD USAGE SUMMARY\n")
            f.write(f"Generated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n")
            f.write(f"Period: {min(dates_processed)} to {max(dates_processed)} ({len(dates_processed)} days)\n")
            f.write("=" * 70 + "\n\n")

            # 1. TOP KEY COMBINATIONS
            f.write("🔗 TOP KEY COMBINATIONS (ALL TIME)\n")
            f.write("-" * 35 + "\n")
            if overall_key_combinations:
                for i, (combo, count) in enumerate(sorted(overall_key_combinations.items(),
                                         key=lambda x: x[1], reverse=True)[:50], 1):
                    readable_combo = combo.replace('+', ' + ')
                    f.write(f"{i:2d}. {readable_combo:<30} {count:>6} times\n")
            else:
                f.write("    No key combinations recorded\n")

            # 2. TOP NON-CAPITALIZATION KEY COMBINATIONS
            f.write(f"\n🚫 TOP NON-CAPITALIZATION KEY COMBINATIONS (ALL TIME)\n")
            f.write("-" * 52 + "\n")
            non_cap_combinations = {combo: count for combo, count in overall_key_combinations.items()
                                  if not self.is_capitalization_combo(combo)}

            if non_cap_combinations:
                for i, (combo, count) in enumerate(sorted(non_cap_combinations.items(),
                                         key=lambda x: x[1], reverse=True)[:30], 1):
                    readable_combo = combo.replace('+', ' + ')
                    f.write(f"{i:2d}. {readable_combo:<30} {count:>6} times\n")
            else:
                f.write("    No non-capitalization key combinations recorded\n")

            # 3. TOP SPECIAL KEYS
            f.write(f"\n⌨️  TOP SPECIAL KEYS (ALL TIME)\n")
            f.write("-" * 30 + "\n")
            special_keys = {k: v for k, v in overall_single_keys.items()
                          if not (len(k) == 1 and (k.isalpha() or k.isdigit()))}

            # Add navigation counts
            for nav_key, count in overall_nav_counts.items():
                if count > 0:
                    special_keys[nav_key] = special_keys.get(nav_key, 0) + count

            if special_keys:
                for i, (key, count) in enumerate(sorted(special_keys.items(),
                                       key=lambda x: x[1], reverse=True)[:25], 1):
                    readable_key = self.get_readable_key_name(key)
                    f.write(f"{i:2d}. {readable_key:<30} {count:>6} times\n")
            else:
                f.write("    No special keys recorded\n")

            # 4. TOP COMMON PHRASES
            f.write(f"\n💬 TOP COMMON PHRASES (ALL TIME)\n")
            f.write("-" * 32 + "\n")
            if overall_phrases:
                for i, (phrase, count) in enumerate(sorted(overall_phrases.items(),
                                       key=lambda x: x[1], reverse=True)[:20], 1):
                    f.write(f"{i:2d}. \"{phrase}\"{'.' * (40 - len(phrase))} {count:>3} times\n")
            else:
                f.write("    No common phrases found\n")

            # SUMMARY STATISTICS
            total_combos = sum(overall_key_combinations.values())
            total_keys = sum(overall_single_keys.values()) + sum(overall_nav_counts.values())

            f.write(f"\n📈 OVERALL STATISTICS\n")
            f.write("-" * 20 + "\n")
            f.write(f"Days tracked:                   {len(dates_processed):,}\n")
            f.write(f"Total key combinations pressed: {total_combos:,}\n")
            f.write(f"Total individual keys pressed:  {total_keys:,}\n")
            f.write(f"Unique combinations used:       {len(overall_key_combinations):,}\n")
            f.write(f"Unique individual keys used:    {len(overall_single_keys):,}\n")
            f.write(f"Total keyboard interactions:    {total_combos + total_keys:,}\n")
            
            if len(dates_processed) > 0:
                avg_daily_interactions = (total_combos + total_keys) / len(dates_processed)
                f.write(f"Average daily interactions:     {avg_daily_interactions:,.1f}\n")

        print(f"✅ Overall summary generated: {summary_file}")
        return summary_file


if __name__ == "__main__":
    logger = KeyboardLogger()
    logger.start_logging()
