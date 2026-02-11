"""Configuration for the ARTI Academics course auto-player."""

import os
from dotenv import load_dotenv

load_dotenv()

# Anthropic API key for Claude quiz answering
ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY", "")

# Claude model to use for answering quiz questions
CLAUDE_MODEL = os.getenv("CLAUDE_MODEL", "claude-sonnet-4-20250514")

# How often to check the page state (seconds)
POLL_INTERVAL = float(os.getenv("POLL_INTERVAL", "3"))

# Course URL (ARTI Academics LMS)
COURSE_URL = os.getenv("COURSE_URL", "https://lms.artiacademics.com")

# Browser settings
HEADLESS = os.getenv("HEADLESS", "false").lower() == "true"
SLOW_MO = int(os.getenv("SLOW_MO", "100"))  # ms between actions for stability
