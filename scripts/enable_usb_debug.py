#!/usr/bin/env python3
"""Turn on USB debugging on a ZTE F50 (MU300) through its stock web admin
HTTP API, without touching a browser.

Useful after a factory reset or bootloader unlock wipes the setting and you
have no screen to tap through Settings. Reverse-engineered from the admin
page's own js/service.js (LOGIN and USB_PORT_SETTING goformIds, SHA256-based
challenge-response auth).

Usage:
    python3 enable_usb_debug.py [--host 192.168.0.1] [--password admin]

Run on the computer whose USB (or the device's own USB-ethernet interface)
reaches the admin page at http://<host>/.
"""
import argparse
import hashlib
import http.cookiejar
import json
import urllib.parse
import urllib.request


def sha256_upper(s: str) -> str:
    return hashlib.sha256(s.encode()).hexdigest().upper()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="192.168.0.1")
    ap.add_argument("--password", default="admin", help="admin web UI password")
    args = ap.parse_args()

    base = f"http://{args.host}"
    opener = urllib.request.build_opener(
        urllib.request.ProxyHandler({}),
        urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()),
    )

    def request(path, data=None):
        body = urllib.parse.urlencode(data).encode() if data else None
        req = urllib.request.Request(base + path, data=body, headers={"Referer": base + "/index.html"})
        return json.loads(opener.open(req, timeout=8).read())

    def get_cmd(cmd):
        return request(f"/goform/goform_get_cmd_process?isTest=false&multi_data=1&cmd={cmd}")

    status = get_cmd("psw_fail_num_str,login_lock_time,wa_inner_version,cr_version")
    print("device:", status.get("wa_inner_version"), status.get("cr_version"))

    login_digest = get_cmd("LD")["LD"]
    password_hash = sha256_upper(sha256_upper(args.password) + login_digest)
    result = request("/goform/goform_set_cmd_process", {
        "isTest": "false", "goformId": "LOGIN", "password": password_hash,
    })
    print("login:", result)
    if str(result.get("result")) not in ("0", "4"):
        raise SystemExit("login failed - wrong password?")

    # Requests after login (other than LOGIN/SET_WEB_LANGUAGE) carry an "AD"
    # token: SHA256(SHA256(wa_inner_version + cr_version) + a fresh RD nonce).
    seed = sha256_upper(status["wa_inner_version"] + status["cr_version"])
    ad_token = sha256_upper(seed + get_cmd("RD")["RD"])
    result = request("/goform/goform_set_cmd_process", {
        "isTest": "false", "goformId": "USB_PORT_SETTING",
        "usb_port_switch": "1", "AD": ad_token,
    })
    print("usb_port_switch:", result)
    print("current state:", get_cmd("usb_port_switch"))


if __name__ == "__main__":
    main()
