"""Terminal helpers: colours, banners, key/value tables, prompts."""
from __future__ import annotations

import os
import re
import sys

_COLOR = sys.stdout.isatty() and "NO_COLOR" not in os.environ


def _c(code: str) -> str:
    return code if _COLOR else ""


Re = _c("\033[1;31m")
Gr = _c("\033[1;32m")
Ye = _c("\033[1;33m")
Cy = _c("\033[1;36m")
Wh = _c("\033[1;37m")
Rs = _c("\033[0m")

_LOGO = r"""
       ________               __      ______                __
      / ____/ /_  ____  _____/ /_    /_  __/________ ______/ /__
     / / __/ __ \/ __ \/ ___/ __/_____/ / / ___/ __ `/ ___/ //_/
    / /_/ / / / / /_/ (__  ) /_/_____/ / / /  / /_/ / /__/ ,<
    \____/_/ /_/\____/____/\__/     /_/ /_/   \__,_/\___/_/|_|
"""

_GHOST = r"""
         .-.
       .'   `.          --------------------------------
       :g g   :         | GHOST - TRACKER - LOCATION   |
       : o    `.        |       @CODE BY HUNXBYTS      |
      :         ``.     --------------------------------
     :             `.
    :  :         .   `.
    :   :          ` . `.
     `.. :            `. ``;
        `:;             `:'
           :              `.
            `.              `.     .
              `'`'`'`---..,___`;.-'
"""


_CONTROL_RE = re.compile(r"[\x00-\x1f\x7f-\x9f]")


def sanitize(value: object) -> str:
    """Make untrusted text (provider replies, EXIF, history) safe to print.

    Control characters, including ESC, are replaced so remote data cannot clear the
    screen, retitle the window or hide text with terminal escape sequences.
    """
    return _CONTROL_RE.sub("?", str(value))


def clear() -> None:
    if sys.stdout.isatty():
        os.system("cls" if os.name == "nt" else "clear")


def banner(version: str) -> None:
    print(f"{Wh}{_LOGO}")
    print(f"              {Wh}[ + ]  C O D E   B Y  H U N X  [ + ]  {Cy}v{version}{Rs}\n")


def run_banner() -> None:
    print(f"{Wh}{_GHOST}{Rs}")


def header(title: str) -> None:
    print(f"\n {Wh}========== {Gr}{title} {Wh}=========={Rs}")


def kv(label: str, value: object, width: int = 20) -> None:
    print(f" {Wh}{sanitize(label):<{width}}:{Gr} {sanitize(value)}{Rs}")


def info(msg: str) -> None:
    print(f" {Wh}[ {Cy}* {Wh}] {sanitize(msg)}{Rs}")


def ok(msg: str) -> None:
    print(f" {Wh}[ {Gr}+ {Wh}] {sanitize(msg)}{Rs}")


def warn(msg: str) -> None:
    print(f" {Wh}[ {Ye}! {Wh}] {Ye}{sanitize(msg)}{Rs}")


def error(msg: str) -> None:
    print(f" {Wh}[ {Re}! {Wh}] {Re}{sanitize(msg)}{Rs}")


def prompt(text: str) -> str:
    return input(f"\n {Wh}{text} {Gr}").strip()


def confirm(text: str, default: bool = False) -> bool:
    suffix = "[Y/n]" if default else "[y/N]"
    answer = prompt(f"{text} {suffix} :").lower()
    if not answer:
        return default
    return answer in ("y", "yes", "ya")
