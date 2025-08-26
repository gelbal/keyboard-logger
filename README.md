# Keyboard Logger

A Python-based keyboard usage tracker that monitors and analyzes your typing patterns and key combinations.

## Features

- **Key Combination Tracking**: Captures all modifier+key combinations (cmd+c, ctrl+v, shift+a, etc.)
- **Special Key Monitoring**: Tracks arrow keys, function keys, media controls, and system keys
- **Text Session Recording**: Logs actual text input with navigation indicators
- **Daily Summary Reports**: Generates comprehensive usage analytics

## Usage

### Start Logging
```bash
uv run python keyboard_logger.py
```

## Output Files

- `logs/keyboard_log_YYYY-MM-DD.txt` - Raw event log (JSON format)
- `logs/daily_summary_YYYY-MM-DD.txt` - Human-readable usage report

## Daily Summary Sections

1. **🔗 Top Key Combinations** - Most used shortcuts (50 entries)
2. **🚫 Top Non-Capitalization Key Combinations** - Complex shortcuts excluding simple letter capitalization (30 entries)
3. **⌨️ Top Special Keys** - Navigation, function, and system keys (20 entries)
4. **💬 Top Common Phrases** - Frequently typed phrases and word combinations

## macOS Setup

1. Run the script once to trigger permission prompt
2. Go to System Preferences > Security & Privacy > Privacy > Accessibility
3. Add Terminal (or your terminal app) to allowed applications
4. Restart the script
