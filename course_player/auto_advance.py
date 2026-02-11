#!/usr/bin/env python3
"""
ARTI Academics Course Auto-Player

Automatically advances through online training courses by:
1. Dismissing "Are you still there?" idle popups
2. Answering quiz questions using Claude AI
3. Retrying quizzes on failure
4. Clicking 'Next' to continue training after quizzes

Usage:
    python auto_advance.py [--course-url URL]

Requires:
    - ANTHROPIC_API_KEY in .env or environment
    - Playwright browsers installed (run: playwright install chromium)
"""

import argparse
import json
import re
import sys
import time
import traceback

import anthropic
from playwright.sync_api import sync_playwright, Page, ElementHandle, TimeoutError as PlaywrightTimeout

from config import (
    ANTHROPIC_API_KEY,
    CLAUDE_MODEL,
    POLL_INTERVAL,
    COURSE_URL,
    HEADLESS,
    SLOW_MO,
)


class QuizAnswerer:
    """Uses Claude AI to determine correct answers for quiz questions."""

    def __init__(self):
        if not ANTHROPIC_API_KEY:
            print("ERROR: ANTHROPIC_API_KEY is required. Set it in .env or environment.")
            sys.exit(1)
        self.client = anthropic.Anthropic(api_key=ANTHROPIC_API_KEY)

    def get_answer(self, question: str, options: list[str], context: str = "") -> int:
        """
        Ask Claude for the correct answer to a quiz question.

        Args:
            question: The quiz question text
            options: List of answer option strings
            context: Optional course/topic context

        Returns:
            Zero-based index of the correct answer
        """
        options_text = "\n".join(f"  {i}: {opt}" for i, opt in enumerate(options))

        prompt = f"""You are answering a multiple-choice quiz question from an online training course.
{f"Course context: {context}" if context else ""}

Question: {question}

Options:
{options_text}

Reply with ONLY a JSON object in this exact format:
{{"answer_index": <zero-based index of correct answer>, "reasoning": "<brief explanation>"}}

Pick the single best answer. Reply with valid JSON only, nothing else."""

        try:
            response = self.client.messages.create(
                model=CLAUDE_MODEL,
                max_tokens=300,
                messages=[{"role": "user", "content": prompt}],
            )
            text = response.content[0].text.strip()
            # Extract JSON from response (handle markdown code blocks)
            json_match = re.search(r'\{[^}]+\}', text)
            if json_match:
                result = json.loads(json_match.group())
                idx = int(result["answer_index"])
                reasoning = result.get("reasoning", "")
                print(f"    Claude says: option {idx} — {reasoning}")
                if 0 <= idx < len(options):
                    return idx
                print(f"    WARNING: index {idx} out of range, defaulting to 0")
                return 0
            else:
                print(f"    WARNING: Could not parse Claude response: {text}")
                return 0
        except Exception as e:
            print(f"    ERROR calling Claude API: {e}")
            return 0


class CourseAutoPlayer:
    """Main automation controller for the ARTI Academics LMS."""

    # Selectors for common page elements (CSS selectors)
    # These target the ARTI Academics LMS interface seen in the screenshots
    STILL_THERE_SELECTORS = [
        # Modal/dialog with "are you still there" text
        "text='Yes'",
        "text='Yes, I'm still here'",
        "text='I'm still here'",
        "text='Continue'",
        "button:has-text('Yes')",
        "button:has-text('Continue')",
        ".modal button:has-text('Yes')",
        ".modal button:has-text('Continue')",
        "[class*='idle'] button",
        "[class*='still-there'] button",
        "[class*='stillThere'] button",
        "#still-there-yes",
    ]

    STILL_THERE_TEXT_PATTERNS = [
        "are you still there",
        "still watching",
        "are you still watching",
        "still here",
        "inactivity",
        "idle",
    ]

    QUIZ_INDICATORS = [
        "[class*='quiz']",
        "[class*='Quiz']",
        "[class*='question']",
        "[class*='Question']",
        "[class*='assessment']",
        "[class*='Assessment']",
        "[class*='exam']",
        "form[class*='quiz']",
        ".quiz-container",
        ".question-container",
        "#quiz",
    ]

    NEXT_BUTTON_SELECTORS = [
        "text='Next'",
        "text='NEXT'",
        "text='next'",
        "button:has-text('Next')",
        "a:has-text('Next')",
        "input[value='Next']",
        ".next-button",
        "#next-btn",
        "[class*='next']",
        "text='Continue'",
        "button:has-text('Continue')",
        "text='Next Lesson'",
        "text='Next Module'",
    ]

    SUBMIT_SELECTORS = [
        "text='Submit'",
        "text='SUBMIT'",
        "button:has-text('Submit')",
        "input[type='submit']",
        "button[type='submit']",
        ".submit-button",
        "#submit-btn",
        "text='Submit Answer'",
        "text='Submit Answers'",
        "text='Check Answer'",
        "text='Grade'",
    ]

    def __init__(self, page: Page, course_context: str = ""):
        self.page = page
        self.quiz_answerer = QuizAnswerer()
        self.course_context = course_context
        self.quiz_attempts = 0
        self.questions_answered = 0
        self.idle_dismissals = 0

    def run(self):
        """Main loop — continuously monitors and interacts with the course."""
        print("\n=== ARTI Academics Course Auto-Player ===")
        print(f"Polling every {POLL_INTERVAL}s for idle checks, quizzes, and navigation...\n")

        while True:
            try:
                self._tick()
            except PlaywrightTimeout:
                pass  # Element not found within timeout, normal
            except Exception as e:
                print(f"[ERROR] {e}")
                traceback.print_exc()

            time.sleep(POLL_INTERVAL)

    def _tick(self):
        """Single poll cycle: check for idle popup, quiz, or next button."""
        # Priority 1: Dismiss "Are you still there?"
        if self._handle_still_there():
            return

        # Priority 2: Handle quiz questions
        if self._handle_quiz():
            return

        # Priority 3: Click "Next" to advance
        if self._handle_next_button():
            return

    # ------------------------------------------------------------------
    # "Are you still there?" handler
    # ------------------------------------------------------------------

    def _handle_still_there(self) -> bool:
        """Detect and dismiss the idle/inactivity popup."""
        # Check if page body text contains idle-related phrases
        try:
            body_text = self.page.inner_text("body", timeout=2000).lower()
        except Exception:
            return False

        is_idle_popup = any(p in body_text for p in self.STILL_THERE_TEXT_PATTERNS)
        if not is_idle_popup:
            # Also check for visible modals/overlays
            for sel in ["[class*='modal']", "[class*='overlay']", "[class*='dialog']",
                        "[role='dialog']", "[role='alertdialog']"]:
                try:
                    modal = self.page.query_selector(sel)
                    if modal and modal.is_visible():
                        modal_text = modal.inner_text().lower()
                        if any(p in modal_text for p in self.STILL_THERE_TEXT_PATTERNS):
                            is_idle_popup = True
                            break
                except Exception:
                    continue

        if not is_idle_popup:
            return False

        print("[IDLE] Detected 'Are you still there?' popup — dismissing...")

        # Try each known button selector
        for selector in self.STILL_THERE_SELECTORS:
            try:
                btn = self.page.query_selector(selector)
                if btn and btn.is_visible():
                    btn.click()
                    self.idle_dismissals += 1
                    print(f"  Clicked '{selector}' (total dismissals: {self.idle_dismissals})")
                    time.sleep(1)
                    return True
            except Exception:
                continue

        # Fallback: find any visible button inside a modal-like container
        try:
            for container_sel in ["[role='dialog']", "[class*='modal']", "[class*='overlay']"]:
                container = self.page.query_selector(container_sel)
                if container and container.is_visible():
                    buttons = container.query_selector_all("button")
                    for btn in buttons:
                        if btn.is_visible():
                            btn.click()
                            self.idle_dismissals += 1
                            print(f"  Clicked fallback button in {container_sel} "
                                  f"(total dismissals: {self.idle_dismissals})")
                            time.sleep(1)
                            return True
        except Exception:
            pass

        print("  WARNING: Could not find dismiss button")
        return False

    # ------------------------------------------------------------------
    # Quiz handler
    # ------------------------------------------------------------------

    def _handle_quiz(self) -> bool:
        """Detect a quiz page, answer all questions, and submit."""
        if not self._is_quiz_page():
            return False

        print("[QUIZ] Quiz detected — answering questions...")
        self.quiz_attempts += 1

        # Process all visible questions on the page
        answered_any = self._answer_all_questions()

        if answered_any:
            # Submit the quiz
            time.sleep(1)
            self._click_submit()

            # Wait for results to load
            time.sleep(3)

            # Check if we passed or failed
            if self._check_quiz_failed():
                print(f"[QUIZ] Failed attempt #{self.quiz_attempts} — retrying...")
                self._handle_quiz_retry()
                return True
            else:
                print(f"[QUIZ] Passed! (attempt #{self.quiz_attempts})")
                self.quiz_attempts = 0
                # Look for Next button after passing
                time.sleep(2)
                self._handle_next_button()
                return True

        return False

    def _is_quiz_page(self) -> bool:
        """Check if the current page contains a quiz."""
        # Check for quiz-specific selectors
        for selector in self.QUIZ_INDICATORS:
            try:
                el = self.page.query_selector(selector)
                if el and el.is_visible():
                    return True
            except Exception:
                continue

        # Check for radio buttons or checkboxes with question-like text
        try:
            radios = self.page.query_selector_all("input[type='radio']")
            if len(radios) >= 2:
                body_text = self.page.inner_text("body", timeout=2000).lower()
                quiz_keywords = ["question", "quiz", "select the", "choose the",
                                 "which of the following", "what is", "true or false",
                                 "correct answer"]
                if any(kw in body_text for kw in quiz_keywords):
                    return True
        except Exception:
            pass

        return False

    def _answer_all_questions(self) -> bool:
        """Find and answer all quiz questions on the current page."""
        questions = self._extract_questions()
        if not questions:
            print("  WARNING: Quiz detected but could not extract questions")
            return False

        print(f"  Found {len(questions)} question(s)")

        for i, q in enumerate(questions):
            print(f"\n  Q{i+1}: {q['text'][:100]}...")
            for j, opt in enumerate(q["options"]):
                print(f"    [{j}] {opt['text'][:80]}")

            # Ask Claude for the answer
            option_texts = [o["text"] for o in q["options"]]
            answer_idx = self.quiz_answerer.get_answer(
                q["text"], option_texts, self.course_context
            )

            # Click the correct radio button / checkbox
            target = q["options"][answer_idx]
            try:
                target["element"].click()
                self.questions_answered += 1
                print(f"    Selected option {answer_idx}: {target['text'][:60]}")
                time.sleep(0.5)
            except Exception as e:
                print(f"    ERROR clicking option: {e}")

            # Some quizzes show one question at a time with a "Next" between them
            self._click_question_next()
            time.sleep(1)

        return True

    def _extract_questions(self) -> list[dict]:
        """
        Extract quiz questions and their answer options from the page.

        Returns a list of dicts:
        [
            {
                "text": "What is ...?",
                "options": [
                    {"text": "Option A", "element": <ElementHandle>},
                    ...
                ]
            },
            ...
        ]
        """
        questions = []

        # Strategy 1: Look for question containers with grouped radio buttons
        question_containers = self._find_question_containers()
        if question_containers:
            for container in question_containers:
                q = self._parse_question_container(container)
                if q:
                    questions.append(q)
            if questions:
                return questions

        # Strategy 2: Group radio buttons by their 'name' attribute
        questions = self._extract_by_radio_groups()
        if questions:
            return questions

        # Strategy 3: Fallback — treat the whole page as one question
        questions = self._extract_single_question_fallback()
        return questions

    def _find_question_containers(self) -> list[ElementHandle]:
        """Find DOM containers that each hold one quiz question."""
        container_selectors = [
            ".question",
            ".quiz-question",
            "[class*='question-container']",
            "[class*='questionContainer']",
            "[class*='quiz-item']",
            "[class*='quizItem']",
            "fieldset",
            ".form-group:has(input[type='radio'])",
            "[data-question]",
            "[class*='assessment-question']",
        ]
        for sel in container_selectors:
            try:
                containers = self.page.query_selector_all(sel)
                visible = [c for c in containers if c.is_visible()]
                if visible:
                    return visible
            except Exception:
                continue
        return []

    def _parse_question_container(self, container: ElementHandle) -> dict | None:
        """Parse a single question container into question text + options."""
        try:
            full_text = container.inner_text()
            lines = [l.strip() for l in full_text.split("\n") if l.strip()]
            if not lines:
                return None

            # Try to find radio/checkbox inputs
            radios = container.query_selector_all(
                "input[type='radio'], input[type='checkbox']"
            )
            if not radios:
                return None

            # Question text is usually in a heading, label, or the first text block
            question_text = ""
            for tag in ["h1", "h2", "h3", "h4", "p", "span", "div", "label"]:
                el = container.query_selector(f"{tag}:not(:has(input))")
                if el:
                    t = el.inner_text().strip()
                    if len(t) > 10 and "?" in t or len(t) > 30:
                        question_text = t
                        break
            if not question_text:
                question_text = lines[0]

            # Extract options
            options = []
            for radio in radios:
                label_text = self._get_radio_label(radio)
                if label_text:
                    options.append({"text": label_text, "element": radio})

            if options:
                return {"text": question_text, "options": options}
        except Exception:
            pass
        return None

    def _get_radio_label(self, radio: ElementHandle) -> str:
        """Get the visible label text for a radio button."""
        try:
            # Check for associated <label> via 'for' attribute
            radio_id = radio.get_attribute("id")
            if radio_id:
                label = self.page.query_selector(f"label[for='{radio_id}']")
                if label:
                    return label.inner_text().strip()

            # Check parent <label>
            parent = radio.evaluate_handle("el => el.closest('label')")
            if parent:
                text = parent.inner_text()
                if text and text.strip():
                    return text.strip()

            # Check next sibling text
            text = radio.evaluate(
                "el => el.nextSibling ? el.nextSibling.textContent : ''"
            )
            if text and text.strip():
                return text.strip()

            # Check parent element text
            parent_text = radio.evaluate(
                "el => el.parentElement ? el.parentElement.innerText : ''"
            )
            if parent_text:
                return parent_text.strip()
        except Exception:
            pass
        return ""

    def _extract_by_radio_groups(self) -> list[dict]:
        """Group radio buttons by name attribute to find questions."""
        questions = []
        try:
            radios = self.page.query_selector_all("input[type='radio']")
            if not radios:
                return []

            # Group by name
            groups: dict[str, list] = {}
            for radio in radios:
                name = radio.get_attribute("name") or "default"
                groups.setdefault(name, []).append(radio)

            body_text = self.page.inner_text("body", timeout=2000)

            for name, group_radios in groups.items():
                options = []
                for radio in group_radios:
                    label = self._get_radio_label(radio)
                    if label:
                        options.append({"text": label, "element": radio})

                if len(options) >= 2:
                    # Try to find the question text near these radios
                    q_text = self._find_question_text_near(group_radios[0], body_text)
                    questions.append({"text": q_text, "options": options})

        except Exception:
            pass
        return questions

    def _find_question_text_near(self, radio: ElementHandle, body_text: str) -> str:
        """Attempt to find question text near a radio button group."""
        try:
            # Look for preceding heading or paragraph
            text = radio.evaluate("""el => {
                let node = el.closest('.question, fieldset, .form-group, [class*="question"]');
                if (node) {
                    let heading = node.querySelector('h1,h2,h3,h4,p,legend,.question-text');
                    if (heading) return heading.innerText;
                }
                // Walk up and look at previous siblings
                let parent = el.parentElement;
                while (parent) {
                    let prev = parent.previousElementSibling;
                    if (prev && (prev.tagName === 'P' || prev.tagName.match(/^H[1-6]$/))) {
                        return prev.innerText;
                    }
                    parent = parent.parentElement;
                    if (parent && parent.tagName === 'BODY') break;
                }
                return '';
            }""")
            if text and text.strip():
                return text.strip()
        except Exception:
            pass
        return "(Question text not found)"

    def _extract_single_question_fallback(self) -> list[dict]:
        """Fallback: treat visible radios as one question."""
        try:
            radios = self.page.query_selector_all("input[type='radio']")
            visible_radios = [r for r in radios if r.is_visible()]
            if len(visible_radios) < 2:
                return []

            options = []
            for radio in visible_radios:
                label = self._get_radio_label(radio)
                if label:
                    options.append({"text": label, "element": radio})

            if options:
                body = self.page.inner_text("body", timeout=2000)
                # Try to extract question from body text
                lines = [l.strip() for l in body.split("\n") if l.strip()]
                q_text = ""
                for line in lines:
                    if "?" in line and len(line) > 15:
                        q_text = line
                        break
                if not q_text:
                    q_text = lines[0] if lines else "(Unknown question)"
                return [{"text": q_text, "options": options}]
        except Exception:
            pass
        return []

    def _click_question_next(self):
        """Some quizzes have a 'Next' between individual questions."""
        next_selectors = [
            "button:has-text('Next Question')",
            "button:has-text('Next')",
            "a:has-text('Next Question')",
            ".question-next",
        ]
        for sel in next_selectors:
            try:
                btn = self.page.query_selector(sel)
                if btn and btn.is_visible():
                    # Only click if this looks like a within-quiz next, not a page-level next
                    btn_text = btn.inner_text().strip().lower()
                    if "next" in btn_text and "lesson" not in btn_text and "module" not in btn_text:
                        btn.click()
                        time.sleep(1)
                        return
            except Exception:
                continue

    def _click_submit(self):
        """Click the quiz submit button."""
        for selector in self.SUBMIT_SELECTORS:
            try:
                btn = self.page.query_selector(selector)
                if btn and btn.is_visible():
                    btn.click()
                    print("  Submitted quiz answers")
                    return True
            except Exception:
                continue
        print("  WARNING: Could not find submit button")
        return False

    def _check_quiz_failed(self) -> bool:
        """Check if the quiz result indicates failure."""
        try:
            body_text = self.page.inner_text("body", timeout=2000).lower()
            fail_phrases = [
                "you did not pass",
                "you failed",
                "did not meet",
                "try again",
                "retake",
                "not passed",
                "score: 0",
                "incorrect",
                "you have not passed",
                "failed the quiz",
                "below passing",
                "minimum score",
            ]
            pass_phrases = [
                "you passed",
                "congratulations",
                "successfully completed",
                "passed the quiz",
                "score: 100",
                "all correct",
                "well done",
                "passed!",
            ]

            has_fail = any(p in body_text for p in fail_phrases)
            has_pass = any(p in body_text for p in pass_phrases)

            if has_pass and not has_fail:
                return False
            if has_fail:
                return True
        except Exception:
            pass
        return False

    def _handle_quiz_retry(self):
        """Handle retaking a failed quiz."""
        retry_selectors = [
            "text='Retake'",
            "text='Retry'",
            "text='Try Again'",
            "text='Retake Quiz'",
            "button:has-text('Retake')",
            "button:has-text('Retry')",
            "button:has-text('Try Again')",
            "a:has-text('Retake')",
            "a:has-text('Try Again')",
            "[class*='retry']",
            "[class*='retake']",
        ]
        for sel in retry_selectors:
            try:
                btn = self.page.query_selector(sel)
                if btn and btn.is_visible():
                    btn.click()
                    print("  Clicked retry button — retaking quiz...")
                    time.sleep(3)
                    return
            except Exception:
                continue
        print("  WARNING: Could not find retry button, will check again next cycle")

    # ------------------------------------------------------------------
    # Navigation handler
    # ------------------------------------------------------------------

    def _handle_next_button(self) -> bool:
        """Click 'Next' to advance to the next training section."""
        for selector in self.NEXT_BUTTON_SELECTORS:
            try:
                btn = self.page.query_selector(selector)
                if btn and btn.is_visible():
                    # Avoid clicking Next if we're in the middle of a quiz
                    if self._is_quiz_page():
                        return False
                    btn.click()
                    print(f"[NAV] Clicked 'Next' to advance training")
                    time.sleep(2)
                    return True
            except Exception:
                continue
        return False


def main():
    parser = argparse.ArgumentParser(
        description="ARTI Academics Course Auto-Player"
    )
    parser.add_argument(
        "--course-url",
        default=COURSE_URL,
        help="URL of the course (default: from config/env)",
    )
    parser.add_argument(
        "--context",
        default="",
        help="Course topic context to help Claude answer questions (e.g., 'HIPAA compliance training')",
    )
    parser.add_argument(
        "--headless",
        action="store_true",
        default=HEADLESS,
        help="Run browser in headless mode",
    )
    args = parser.parse_args()

    print("Starting ARTI Academics Course Auto-Player...")
    print(f"  Course URL: {args.course_url}")
    print(f"  Headless:   {args.headless}")
    print(f"  Claude model: {CLAUDE_MODEL}")
    print()

    with sync_playwright() as pw:
        browser = pw.chromium.launch(
            headless=args.headless,
            slow_mo=SLOW_MO,
        )
        context = browser.new_context(
            viewport={"width": 1280, "height": 900},
            user_agent=(
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/120.0.0.0 Safari/537.36"
            ),
        )
        page = context.new_page()

        print(f"Navigating to {args.course_url} ...")
        page.goto(args.course_url, wait_until="domcontentloaded", timeout=60000)
        print("Page loaded. Please log in if needed.")
        print("The auto-player will begin monitoring once you're on a course page.\n")
        print("Press Ctrl+C to stop.\n")

        player = CourseAutoPlayer(page, course_context=args.context)

        try:
            player.run()
        except KeyboardInterrupt:
            print("\n\n=== Session Summary ===")
            print(f"  Idle popups dismissed: {player.idle_dismissals}")
            print(f"  Questions answered:    {player.questions_answered}")
            print(f"  Quiz attempts:         {player.quiz_attempts}")
            print("\nGoodbye!")
        finally:
            browser.close()


if __name__ == "__main__":
    main()
