"""
Selenium WhatsApp Web automation.
Runs in its own thread; reports progress via a callback.
"""

import time
import urllib.parse
import threading
import os
from selenium import webdriver
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from webdriver_manager.chrome import ChromeDriverManager


class WhatsAppSender:
    """One instance = one Chrome session. Reusable across jobs."""

    def __init__(self, profile_dir="./wa_profile"):
        self.profile_dir = profile_dir
        self.driver = None
        self.lock = threading.Lock()

    # ---------- browser lifecycle ----------
    def _build_driver(self):
        opts = Options()
        opts.add_argument("--headless=new")
        opts.add_argument("--no-sandbox")
        opts.add_argument("--disable-dev-shm-usage")
        opts.add_argument("--disable-gpu")
        opts.add_argument("--window-size=1920,1080")
        opts.add_argument("--disable-blink-features=AutomationControlled")
        opts.add_experimental_option("excludeSwitches", ["enable-automation"])
        opts.add_experimental_option("useAutomationExtension", False)

        # CRITICAL: tell ChromeDriver where Chromium actually is
        opts.binary_location = "/usr/bin/chromium"

        # Prefer the system driver installed by apt (guaranteed version match)
        if os.path.exists("/usr/bin/chromedriver"):
            service = Service("/usr/bin/chromedriver")
        else:
            service = Service(ChromeDriverManager().install())

        driver = webdriver.Chrome(service=service, options=opts)
        driver.execute_script(
            "Object.defineProperty(navigator, 'webdriver', {get: () => undefined})"
        )
        return driver

    def start_browser_only(self):
        with self.lock:
            if self.driver is None:
                self.driver = self._build_driver()
                self.driver.get("https://web.whatsapp.com")
            try:
                WebDriverWait(self.driver, 30).until(
                    lambda d: d.find_element(By.CSS_SELECTOR, "canvas")
                )
                time.sleep(2)
            except Exception:
                time.sleep(6)

    def is_logged_in(self):
        if self.driver is None:
            return False
        try:
            self.driver.find_element(By.CSS_SELECTOR, "div[contenteditable='true']")
            return True
        except Exception:
            return False

    def get_qr_png(self):
        if self.driver is None:
            return None
        try:
            return self.driver.get_screenshot_as_png()
        except Exception:
            return None

    def ensure_ready(self, log=print, timeout=180):
        if self.driver is None:
            log("🌐 Opening Chrome...")
            self.driver = self._build_driver()
            self.driver.get("https://web.whatsapp.com")

        try:
            self.driver.find_element(By.CSS_SELECTOR, "div[contenteditable='true']")
            log("✅ WhatsApp Web already loaded.")
            return
        except Exception:
            pass

        log("⏳ Waiting for WhatsApp Web... (scan QR if needed)")
        WebDriverWait(self.driver, timeout).until(
            EC.presence_of_element_located((By.CSS_SELECTOR, "div[contenteditable='true']"))
        )
        log("✅ WhatsApp Web ready.")

    def close(self):
        with self.lock:
            if self.driver:
                try:
                    self.driver.quit()
                except Exception:
                    pass
                self.driver = None

    # ---------- sending ----------
    def _open_chat(self, phone, message=""):
        clean = "".join(c for c in phone if c.isdigit())
        url = f"https://web.whatsapp.com/send?phone={clean}&text={urllib.parse.quote(message)}"
        self.driver.get(url)
        WebDriverWait(self.driver, 30).until(
            EC.presence_of_element_located((By.CSS_SELECTOR, "div[contenteditable='true']"))
        )
        time.sleep(1.5)

    def _type_message(self, message):
        box = WebDriverWait(self.driver, 10).until(
            EC.presence_of_element_located((By.CSS_SELECTOR, "div[contenteditable='true']"))
        )
        box.click()
        box.send_keys(Keys.CONTROL, "a")
        box.send_keys(Keys.DELETE)
        time.sleep(0.2)
        box.send_keys(message)
        time.sleep(0.2)

    def _press_send(self):
        for selector in ("button[aria-label='Send']",
                         "span[data-icon='send']",
                         "div[aria-label='Send']"):
            try:
                btn = WebDriverWait(self.driver, 3).until(
                    EC.element_to_be_clickable((By.CSS_SELECTOR, selector))
                )
                btn.click()
                return
            except Exception:
                continue
        box = self.driver.find_element(By.CSS_SELECTOR, "div[contenteditable='true']")
        box.click()
        box.send_keys(Keys.ENTER)

    def send_repeated(self, phone, message, count, delay=1.5, log=print, on_progress=None):
        with self.lock:
            self.ensure_ready(log=log)
            log(f"📞 Opening chat with {phone}...")
            self._open_chat(phone)

            for i in range(1, count + 1):
                try:
                    self._type_message(message)
                    self._press_send()
                    log(f"✅ Sent {i}/{count}")
                    if on_progress:
                        on_progress(i, count)
                    if i < count:
                        time.sleep(delay)
                except Exception as e:
                    log(f"❌ Failed at {i}/{count}: {e}")
                    try:
                        self._open_chat(phone)
                    except Exception:
                        log("💥 Could not recover. Stopping.")
                        break
            log(f"🎉 Finished — {count} message(s) sent to {phone}")