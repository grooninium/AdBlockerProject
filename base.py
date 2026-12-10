import argparse
import base64
import getpass
import http.client
import json
import logging
import secrets
import select
import socket
import tempfile
import threading
from hmac import compare_digest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit

from selenium import webdriver
from selenium.common.exceptions import NoSuchWindowException
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.common.by import By
from webdriver_manager.chrome import ChromeDriverManager


AD_DOMAINS = (
    "googlesyndication.com",
    "doubleclick.net",
    "adnxs.com",
    "amazon-adsystem.com",
    "taboola.com",
    "outbrain.com",
    "criteo.com",
    "rubiconproject.com",
    "pubmatic.com",
    "openx.net",
    "adsrvr.org",
    "adform.net",
    "smartadserver.com",
    "casalemedia.com",
    "media.net",
    "onesignal.com",
    "onesignal.net",
    "pushengage.com",
    "pushalert.co",
    "pushcrew.com",
    "pushwoosh.com",
    "wonderpush.com",
    "izooto.com",
    "pushassist.com",
    "pushnami.com",
)
AD_URL_PATTERNS = tuple("*{}".format(domain) for domain in AD_DOMAINS) + (
    "*://*/ads/*",
    "*://*/pagead/*",
    "*://*/adserver/*",
    "*://*/adservice/*",
)
BANNER_AD_SELECTORS = (
    "ins.adsbygoogle",
    "[data-ad]",
    "[data-ad-slot]",
    "[data-ad-client]",
    "[data-google-query-id]",
    '[id^="google_ads_iframe"]',
    '[id^="div-gpt-ad"]',
    'iframe[src*="googlesyndication.com"]',
    'iframe[src*="doubleclick.net"]',
    'object[type="application/x-shockwave-flash"]',
    'embed[type="application/x-shockwave-flash"]',
    'object[data*=".swf" i]',
    'embed[src*=".swf" i]',
    'img[src*="/ad/"]',
    'img[src*="/ads/"]',
    'img[src*="/ad_" i]',
    'img[src*="/ads_" i]',
    'img[src*="/banner/"]',
    'img[src*="ad-banner" i]',
    'img[src*="banner-ad" i]',
    'img[src*="advert" i]',
    'img[alt*="advert" i]',
    'img[title*="advert" i]',
    'a[href*="googlesyndication.com"] img',
    'a[href*="doubleclick.net"] img',
    'a[href*="adnxs.com"] img',
    'a[href*="/ad/"] img',
    'a[href*="/ads/"] img',
    'a[href*="advert" i] img',
    ".ad-banner",
    "#ad-banner",
    ".banner-ad",
    "#banner-ad",
    ".ad-container",
    "#ad-container",
    ".ad-slot",
    "#ad-slot",
    ".ad img",
    "#ad img",
    ".ads img",
    "#ads img",
    ".advertisement",
    ".advertisement-banner",
    ".advertising-banner",
    "[data-push-notification]",
    "[data-notification-prompt]",
    '[class*="push-notification" i]',
    '[id*="push-notification" i]',
    '[class*="notification-prompt" i]',
    '[id*="notification-prompt" i]',
    '[class*="webpush" i]',
    '[id*="webpush" i]',
    '[class*="onesignal" i]',
    '[id*="onesignal" i]',
    '[class*="pushengage" i]',
    '[id*="pushengage" i]',
    '[class*="pushalert" i]',
    '[id*="pushalert" i]',
    '[class*="pushcrew" i]',
    '[id*="pushcrew" i]',
    '[class*="pushwoosh" i]',
    '[id*="pushwoosh" i]',
    '[class*="wonderpush" i]',
    '[id*="wonderpush" i]',
    '[class*="izooto" i]',
    '[id*="izooto" i]',
    '[class*="pushassist" i]',
    '[id*="pushassist" i]',
    '[class*="pushnami" i]',
    '[id*="pushnami" i]',
    '[class*="floating-ad" i]',
    '[id*="floating-ad" i]',
    '[class*="sticky-ad" i]',
    '[id*="sticky-ad" i]',
    '[class*="overlay-ad" i]',
    '[id*="overlay-ad" i]',
    '[class*="interstitial-ad" i]',
    '[id*="interstitial-ad" i]',
)
BANNER_AD_CSS = ",\n".join(BANNER_AD_SELECTORS) + (
    " { display: none !important; visibility: hidden !important; }"
)
BANNER_AD_SIZES = (
    "970x250",
    "970x90",
    "970x300",
    "728x90",
    "468x60",
    "336x280",
    "300x250",
    "300x600",
    "300x1050",
    "320x100",
    "320x50",
    "300x50",
    "250x250",
    "234x60",
    "200x200",
    "180x150",
    "125x125",
    "120x240",
    "120x90",
    "88x31",
    "160x600",
    "120x600",
    "300x100",
)
BANNER_AD_FILTER_SCRIPT = r"""
(() => {
  if (window.__peerAdBannerFilterInstalled) {
    if (window.__peerAdBannerFilterScan) window.__peerAdBannerFilterScan();
    return;
  }
  window.__peerAdBannerFilterInstalled = true;

  const css = %s;
  const adSizes = new Set(%s);
  const adDomains = %s;
  const candidates =
    "iframe, object, embed, img, [id], [class], [aria-label], [title], [role], [aria-modal], [data-ad], [style*='position' i]";
  const adWords =
    /(^|[^a-z0-9])(?:ad|ads|advert(?:isement|ising)?|sponsor(?:ed)?)(?=$|[^a-z0-9])/i;
  const pushAdWords =
    /(?:web[\s_-]*push|push[\s_-]*(?:notification|prompt|permission|subscription|subscribe|banner|popup|toast)|notification[\s_-]*(?:prompt|permission|subscription|subscribe|banner|popup|toast|modal)|subscribe[\s_-]*(?:push|notification))/i;
  const notificationPromptText =
    /(?:allow|enable|turn on|subscribe to|receive)[\s\S]{0,40}(?:push(?:\s+notifications?)?|notifications?)/i;
  const bannerWord = /(^|[^a-z0-9])banner(?=$|[^a-z0-9])/i;
  const adPath =
    /(?:^|[/?&=_-])(?:ad|ads|advertisement|advertising|banner)(?=$|[/?&=_.-])/i;
  const isAdUrl = value => {
    if (adPath.test(value)) return true;
    try {
      const hostname = new URL(value, document.baseURI).hostname.toLowerCase();
      return adDomains.some(
        domain => hostname === domain || hostname.endsWith("." + domain)
      );
    } catch (error) {
      return false;
    }
  };

  const applyStyles = () => {
    const root = document.head || document.documentElement;
    if (!root) return;
    let style = document.getElementById("adblocker-banner-filter");
    if (!style) {
      style = document.createElement("style");
      style.id = "adblocker-banner-filter";
      root.appendChild(style);
    }
    if (style.textContent !== css) style.textContent = css;
  };

  const hasAdMarker = (element, includeBanner) => {
    const values = [
      element.id,
      element.getAttribute("class") || "",
      element.getAttribute("aria-label") || "",
      element.getAttribute("title") || "",
      element.getAttribute("alt") || ""
    ];
    const normalized = values
      .map(value => value.replace(/([a-z])([A-Z])/g, "$1 $2"))
      .join(" ");
    if (adWords.test(normalized)) return true;
    if (pushAdWords.test(normalized)) return true;
    if (includeBanner && bannerWord.test(normalized)) return true;
    return Array.from(element.attributes).some(attribute =>
      /^data-(?:ad|ads|advert)(?:[-_]|$)/i.test(attribute.name)
    );
  };

  const hide = element => {
    if (element.getAttribute("data-peer-ad-hidden") === "true") {
      if (
        element.style.getPropertyValue("display") !== "none" ||
        element.style.getPropertyPriority("display") !== "important"
      ) {
        element.style.setProperty("display", "none", "important");
      }
      return;
    }
    element.setAttribute("data-peer-ad-hidden", "true");
    element.style.setProperty("display", "none", "important");
  };

  const hasAdSizedMedia = element => {
    const width =
      parseInt(element.getAttribute("width"), 10) ||
      Math.round(element.getBoundingClientRect().width);
    const height =
      parseInt(element.getAttribute("height"), 10) ||
      Math.round(element.getBoundingClientRect().height);
    return adSizes.has(width + "x" + height);
  };

  const isNotificationPrompt = element => {
    const role = element.getAttribute("role");
    const isDialog =
      role === "dialog" || element.getAttribute("aria-modal") === "true";
    const overlayMarker =
      /(?:modal|popup|prompt|toast|slidedown)/i.test(
        (element.id || "") + " " + (element.getAttribute("class") || "")
      );
    if (!isDialog && !overlayMarker) return false;
    const style = window.getComputedStyle(element);
    if (!isDialog && style.position !== "fixed") return false;

    const text = (element.innerText || "").replace(/\s+/g, " ").trim();
    if (!text || text.length > 500 || !notificationPromptText.test(text)) {
      return false;
    }
    return true;
  };

  const hasFloatingHint = element =>
    /(?:floating|sticky|overlay|interstitial|popunder|fixed|banner|modal|dialog)/i.test(
      (element.id || "") + " " +
      (element.getAttribute("class") || "") + " " +
      (element.getAttribute("style") || "") + " " +
      (element.getAttribute("role") || "")
    ) || element.getAttribute("aria-modal") === "true";

  const isInterstitialAd = element => {
    const style = window.getComputedStyle(element);
    const isOverlay =
      style.position === "fixed" ||
      style.position === "sticky" ||
      element.getAttribute("role") === "dialog" ||
      element.getAttribute("aria-modal") === "true";
    if (!isOverlay) return false;

    const rect = element.getBoundingClientRect();
    const viewportArea = Math.max(1, window.innerWidth * window.innerHeight);
    const coverage = (rect.width * rect.height) / viewportArea;
    const spansScreen =
      rect.width >= window.innerWidth * 0.55 &&
      rect.height >= window.innerHeight * 0.35;
    if (!spansScreen && coverage < 0.28) return false;

    const identity =
      (element.id || "") + " " + (element.getAttribute("class") || "");
    const text = (element.innerText || "").replace(/\s+/g, " ").trim();
    const adText =
      /\b(?:advertisement|sponsored|promoted|paid promotion|paid partnership|skip ad)\b/i;
    if (
      /interstitial/i.test(identity) ||
      hasAdMarker(element, true) ||
      (text.length <= 500 && adText.test(text))
    ) {
      return true;
    }

    return Array.from(
      element.querySelectorAll("iframe, object, embed, img")
    ).some(media => {
      const source =
        media.getAttribute("src") || media.getAttribute("data") || "";
      const link = media.closest("a");
      return (
        hasAdMarker(media, true) ||
        isAdUrl(source) ||
        hasAdSizedMedia(media) ||
        (link && isAdUrl(link.href))
      );
    });
  };

  const closeInterstitialAd = element => {
    const closeButton = element.querySelector(
      '[aria-label*="close" i], [title*="close" i], ' +
      '[class*="close" i], [id*="close" i], ' +
      '[class*="dismiss" i], [id*="dismiss" i]'
    );
    if (closeButton) closeButton.click();
    hide(element);
  };

  const isFloatingAd = element => {
    const position = window.getComputedStyle(element).position;
    if (position !== "fixed" && position !== "sticky") return false;
    if (hasAdMarker(element, true) || hasAdSizedMedia(element)) return true;

    const text = (element.innerText || "").replace(/\s+/g, " ").trim();
    if (
      text.length <= 500 &&
      /\b(?:advertisement|sponsored|promoted|paid promotion|paid partnership)\b/i.test(text)
    ) {
      return true;
    }

    return Array.from(
      element.querySelectorAll("iframe, object, embed, img")
    ).some(media => {
      const source =
        media.getAttribute("src") || media.getAttribute("data") || "";
      return (
        hasAdMarker(media, true) ||
        isAdUrl(source) ||
        hasAdSizedMedia(media)
      );
    });
  };

  const inspect = element => {
    if (!element || element.nodeType !== 1) return;
    const tag = element.tagName.toLowerCase();
    const isMedia = ["iframe", "object", "embed", "img"].includes(tag);
    if (hasFloatingHint(element) && isInterstitialAd(element)) {
      closeInterstitialAd(element);
      return;
    }
    if (
      hasAdMarker(element, isMedia) ||
      isNotificationPrompt(element) ||
      ((isMedia || hasFloatingHint(element)) && isFloatingAd(element))
    ) {
      hide(element);
      return;
    }

    if (isMedia) {
      const source =
        element.getAttribute("src") || element.getAttribute("data") || "";
      if (isAdUrl(source)) {
        hide(element);
        return;
      }

      let ancestor = element.parentElement;
      for (let depth = 0; ancestor && depth < 4; depth += 1) {
        if (
          hasAdMarker(ancestor, true) ||
          (hasFloatingHint(ancestor) && isFloatingAd(ancestor))
        ) {
          hide(ancestor);
          return;
        }
        ancestor = ancestor.parentElement;
      }

      const link = tag === "img" ? element.closest("a") : null;
      if (link && (isAdUrl(link.href) || hasAdMarker(link, true))) {
        hide(link);
        return;
      }

      if (tag !== "img" && hasAdSizedMedia(element)) {
        hide(element);
      } else if (tag === "img" && hasAdSizedMedia(element)) {
        if (link && link.querySelectorAll("img").length === 1 && !link.textContent.trim()) {
          hide(link);
        } else {
          hide(element);
        }
      }
    }
  };

  const inspectTree = node => {
    if (!node || node.nodeType !== 1) return;
    inspect(node);
    if (node.querySelectorAll) {
      node.querySelectorAll(candidates).forEach(inspect);
    }
  };

  window.__peerAdBannerFilterScan = () => {
    applyStyles();
    inspectTree(document.documentElement);
  };

  const observer = new MutationObserver(records => {
    applyStyles();
    records.forEach(record => {
      if (record.type === "attributes") {
        inspect(record.target);
      } else {
        record.addedNodes.forEach(inspectTree);
      }
    });
  });
  observer.observe(document, {
    subtree: true,
    childList: true,
    attributes: true,
    attributeFilter: [
      "id", "class", "src", "href", "width", "height", "alt", "title",
      "aria-label", "role", "aria-modal", "data-ad", "data-ad-slot",
      "data-ad-client", "data-ad-unit", "data-google-query-id",
      "data-push-notification", "data-notification-prompt"
    ]
  });

  applyStyles();
  window.__peerAdBannerFilterScan();
  document.addEventListener(
    "DOMContentLoaded",
    window.__peerAdBannerFilterScan,
    { once: true }
  );
})();
""" % (
    json.dumps(BANNER_AD_CSS),
    json.dumps(BANNER_AD_SIZES),
    json.dumps(AD_DOMAINS),
)
HOP_BY_HOP_HEADERS = {
    "connection",
    "keep-alive",
    "proxy-authenticate",
    "proxy-authorization",
    "proxy-connection",
    "te",
    "trailer",
    "transfer-encoding",
    "upgrade",
}


def is_ad_domain(hostname):
    hostname = hostname.lower().rstrip(".")
    return any(
        hostname == domain or hostname.endswith("." + domain)
        for domain in AD_DOMAINS
    )


class PeerProxyHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.0"

    def _authorized(self):
        authorization = self.headers.get("Proxy-Authorization", "")
        scheme, separator, credentials = authorization.partition(" ")
        if not separator or scheme.lower() != "basic":
            return False

        try:
            decoded = base64.b64decode(credentials, validate=True).decode("utf-8")
        except (ValueError, UnicodeDecodeError):
            return False

        username, separator, password = decoded.partition(":")
        return (
            bool(separator)
            and username == "peer"
            and compare_digest(password, self.server.peer_token)
        )

    def _require_authentication(self):
        if self._authorized():
            return True
        self.send_response(407, "Proxy Authentication Required")
        self.send_header("Proxy-Authenticate", 'Basic realm="AdBlocker peer"')
        self.send_header("Content-Length", "0")
        self.end_headers()
        return False

    def _blocked(self, hostname):
        if not is_ad_domain(hostname):
            return False
        self.send_error(403, "Blocked ad domain")
        self.server.logger.info("Blocked ad request for %s", hostname)
        return True

    def do_CONNECT(self):
        if not self._require_authentication():
            return

        try:
            target = urlsplit("//" + self.path)
            hostname = target.hostname
            port = target.port or 443
        except ValueError:
            self.send_error(400, "Invalid CONNECT target")
            return

        if not hostname or not 1 <= port <= 65535:
            self.send_error(400, "Invalid CONNECT target")
            return
        if self._blocked(hostname):
            return

        try:
            upstream = socket.create_connection((hostname, port), timeout=15)
        except OSError as error:
            self.send_error(502, "Could not connect to peer destination")
            self.server.logger.warning("CONNECT to %s failed: %s", hostname, error)
            return

        self.send_response(200, "Connection Established")
        self.end_headers()
        self.close_connection = True
        self._relay(self.connection, upstream)

    def _relay(self, client, upstream):
        sockets = (client, upstream)
        try:
            while True:
                readable, _, exceptional = select.select(sockets, [], sockets, 60)
                if exceptional or not readable:
                    return
                for source in readable:
                    data = source.recv(65536)
                    if not data:
                        return
                    destination = upstream if source is client else client
                    destination.sendall(data)
        except OSError:
            return
        finally:
            upstream.close()

    def _forward_http(self):
        if not self._require_authentication():
            return

        try:
            target = urlsplit(self.path)
            hostname = target.hostname
            port = target.port or 80
        except ValueError:
            self.send_error(400, "Invalid proxy URL")
            return

        if (
            target.scheme.lower() != "http"
            or not hostname
            or target.username is not None
            or target.password is not None
            or not 1 <= port <= 65535
        ):
            self.send_error(400, "Expected an absolute HTTP URL")
            return
        if self._blocked(hostname):
            return

        path = target.path or "/"
        if target.query:
            path += "?" + target.query

        connection_headers = {
            token.strip().lower()
            for value in self.headers.get_all("Connection", [])
            for token in value.split(",")
        }
        headers = {
            name: value
            for name, value in self.headers.items()
            if name.lower() not in HOP_BY_HOP_HEADERS
            and name.lower() not in connection_headers
            and name.lower() != "host"
        }

        content_length = self.headers.get("Content-Length")
        if content_length:
            try:
                body = self.rfile.read(int(content_length))
            except (ValueError, OSError):
                self.send_error(400, "Invalid request body")
                return
        else:
            body = None

        connection = http.client.HTTPConnection(hostname, port, timeout=30)
        response_started = False
        try:
            connection.request(self.command, path, body=body, headers=headers)
            response = connection.getresponse()
            self.send_response(response.status, response.reason)
            response_started = True
            for name, value in response.getheaders():
                if name.lower() not in HOP_BY_HOP_HEADERS:
                    self.send_header(name, value)
            self.send_header("Connection", "close")
            self.end_headers()

            if self.command != "HEAD" and response.status not in (204, 304):
                while True:
                    chunk = response.read(65536)
                    if not chunk:
                        break
                    self.wfile.write(chunk)
            self.close_connection = True
        except (http.client.HTTPException, OSError) as error:
            if not response_started:
                self.send_error(502, "Could not relay peer request")
            self.server.logger.warning("Request to %s failed: %s", hostname, error)
        finally:
            connection.close()

    do_GET = _forward_http
    do_HEAD = _forward_http
    do_POST = _forward_http
    do_PUT = _forward_http
    do_PATCH = _forward_http
    do_DELETE = _forward_http
    do_OPTIONS = _forward_http

    def log_message(self, format_string, *args):
        self.server.logger.info(
            "%s - %s", self.client_address[0], format_string % args
        )


class PeerProxyServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, address, peer_token, logger):
        super().__init__(address, PeerProxyHandler)
        self.peer_token = peer_token
        self.logger = logger


class AdHandler:
    def __init__(self, proxy_server=None, proxy_token=None, stop_event=None):
        logging.basicConfig(
            level=logging.INFO,
            format="%(asctime)s - %(levelname)s - %(message)s",
            filename="ad_handler.log",
        )
        self.logger = logging.getLogger(__name__)
        self._proxy_extension = None
        self.stop_event = stop_event or threading.Event()

        self.chrome_options = Options()
        self.chrome_options.add_argument("--start-maximized")
        self.chrome_options.add_argument("--disable-notifications")
        self.chrome_options.add_experimental_option(
            "prefs",
            {
                "profile.default_content_setting_values.notifications": 2,
                "profile.default_content_setting_values.popups": 2,
            },
        )
        if proxy_server:
            self.chrome_options.add_argument(
                "--proxy-server=http://{}".format(proxy_server)
            )
            self.chrome_options.add_argument("--proxy-bypass-list=<-loopback>")
            self._proxy_extension = self._create_proxy_auth_extension(proxy_token)
            self.chrome_options.add_argument(
                "--load-extension={}".format(self._proxy_extension.name)
            )

        self.driver = webdriver.Chrome(
            service=Service(ChromeDriverManager().install()),
            options=self.chrome_options,
        )
        self._main_window_handle = self.driver.current_window_handle

    @staticmethod
    def _create_proxy_auth_extension(proxy_token):
        import json
        from pathlib import Path

        extension = tempfile.TemporaryDirectory(prefix="adblocker-peer-")
        extension_path = Path(extension.name)
        manifest = {
            "manifest_version": 3,
            "name": "AdBlocker Peer Proxy Authentication",
            "version": "1.0",
            "permissions": ["webRequest", "webRequestAuthProvider"],
            "host_permissions": ["http://*/*", "https://*/*"],
            "background": {"service_worker": "background.js"},
        }
        background = """
chrome.webRequest.onAuthRequired.addListener(
  details => details.isProxy
    ? { authCredentials: { username: "peer", password: %s } }
    : {},
  { urls: ["<all_urls>"] },
  ["blocking"]
);
""" % json.dumps(proxy_token)
        (extension_path / "manifest.json").write_text(
            json.dumps(manifest), encoding="utf-8"
        )
        (extension_path / "background.js").write_text(background, encoding="utf-8")
        return extension

    def handle_popup_ads(self):
        """Close popup advertisements when a close control is available."""
        ad_iframes = [
            "//iframe[contains(@id, 'google_ads')]",
            "//iframe[contains(@id, 'ad')]",
            "//iframe[contains(@class, 'ad')]",
        ]
        for iframe in ad_iframes:
            ad_frames = self.driver.find_elements(By.XPATH, iframe)
            for ad_frame in ad_frames:
                try:
                    self.driver.switch_to.frame(ad_frame)
                    close_buttons = self.driver.find_elements(
                        By.XPATH,
                        "//*[contains(@class, 'close') or contains(@id, 'close')]",
                    )
                    if close_buttons:
                        close_buttons[0].click()
                        self.logger.info("Closed ad in iframe: %s", iframe)
                except Exception as error:
                    self.logger.debug("Could not inspect ad iframe %s: %s", iframe, error)
                finally:
                    self.driver.switch_to.default_content()

    def close_popunder_windows(self):
        """Close windows opened after the original browsing window."""
        handles = list(self.driver.window_handles)
        if self._main_window_handle not in handles:
            self.logger.warning("Original browser window is no longer available")
            return

        for handle in handles:
            if handle == self._main_window_handle:
                continue
            try:
                self.driver.switch_to.window(handle)
                self.driver.close()
                self.logger.info("Closed pop-under browser window")
            except NoSuchWindowException:
                self.logger.debug("Pop-under window closed before it could be handled")

        if self._main_window_handle in self.driver.window_handles:
            self.driver.switch_to.window(self._main_window_handle)
            self.driver.switch_to.default_content()

    def block_ad_networks(self):
        """Block common ad networks in the local browser as well as on the proxy."""
        self.driver.execute_cdp_cmd("Network.enable", {})
        self.driver.execute_cdp_cmd(
            "Network.setBlockedURLs",
            {"urls": list(AD_URL_PATTERNS)},
        )
        self.driver.execute_cdp_cmd(
            "Page.addScriptToEvaluateOnNewDocument",
            {"source": BANNER_AD_FILTER_SCRIPT},
        )

    def block_banner_ads(self):
        """Hide common banner, image, and legacy Flash ads on the current page."""
        self.driver.execute_script(BANNER_AD_FILTER_SCRIPT)

    def browse_website(self, url):
        try:
            if self.stop_event.is_set():
                return
            self.block_ad_networks()
            self.driver.get(url)
            self.logger.info("Navigating to: %s", url)
            self.close_popunder_windows()
            self.block_banner_ads()
            self.handle_popup_ads()
            self.close_popunder_windows()
            self.monitor_ads()
        except Exception as error:
            self.logger.error("Error browsing website: %s", error)

    def monitor_ads(self):
        while not self.stop_event.is_set():
            self.close_popunder_windows()
            self.block_banner_ads()
            self.handle_popup_ads()
            self.close_popunder_windows()
            self.stop_event.wait(5)

    def cleanup(self):
        try:
            self.driver.quit()
        finally:
            if self._proxy_extension is not None:
                self._proxy_extension.cleanup()
            self.logger.info("Browser session ended")


def main():
    parser = argparse.ArgumentParser(
        description="Browse with ad blocking or share ad blocking with a peer."
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--peer-server",
        action="store_true",
        help="run an authenticated ad-blocking proxy for a peer",
    )
    mode.add_argument(
        "--peer-client",
        metavar="HOST",
        help="route this browser through a peer proxy at HOST",
    )
    parser.add_argument(
        "--host",
        default="0.0.0.0",
        help="interface used by the peer server (default: all network interfaces)",
    )
    parser.add_argument("--port", type=int, default=8899, help="peer proxy port")
    parser.add_argument(
        "--url", default="https://example.com", help="website to browse"
    )
    args = parser.parse_args()

    logger = logging.getLogger(__name__)
    if args.peer_server:
        token = secrets.token_urlsafe(32)
        server = PeerProxyServer((args.host, args.port), token, logger)
        print("Peer proxy listening on {}:{}".format(args.host, args.port))
        print("Share this peer token securely with the client: {}".format(token))
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            print("\nStopping peer proxy.")
        finally:
            server.server_close()
        return

    proxy_server = None
    proxy_token = None
    if args.peer_client:
        proxy_server = "{}:{}".format(args.peer_client, args.port)
        proxy_token = getpass.getpass("Peer token: ")
        if not proxy_token:
            parser.error("A peer token is required")

    handler = AdHandler(proxy_server=proxy_server, proxy_token=proxy_token)
    try:
        handler.browse_website(args.url)
    finally:
        handler.cleanup()


if __name__ == "__main__":
    main()
