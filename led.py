"""Control the Vaettlo 32x32 LED panel over Bluetooth LE.

The panel speaks the iPixel Color protocol (it advertises as LED_BLE_8E0C49CD),
so this is a thin wrapper around the pypixelcolor library.
USB only powers it; all data goes over Bluetooth.

Examples (run with the project venv: .venv\\Scripts\\python.exe led.py ...):
    led.py text "Hello"                          # scroll white text
    led.py text "[#ff0000]Red[/] [#00ff00]Green[/]" --anim static
    led.py text "Hi" --color ffaa00 --anim blink --speed 50
    led.py image picture.png                     # PNG/JPG/GIF, auto-resized to 32x32
    led.py image anim.gif --fit                  # pad instead of crop
    led.py clock --style 2 --12h
    led.py brightness 40
    led.py off / led.py on
    led.py info
"""
import argparse

from pypixelcolor import Client, ResizeMethod

ADDRESS = "F9:74:8E:0C:49:CD"  # LED_BLE_8E0C49CD

ANIMATIONS = ["static", "scroll_left", "scroll_right", "scroll_up",
              "scroll_down", "blink", "fade", "snowflake"]


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--address", default=ADDRESS)
    sub = p.add_subparsers(dest="cmd", required=True)

    t = sub.add_parser("text", help="show text")
    t.add_argument("text")
    t.add_argument("--color", default="ffffff", help="hex RGB, no #")
    t.add_argument("--bg", default=None, help="background hex RGB")
    t.add_argument("--anim", default="scroll_left", choices=ANIMATIONS)
    t.add_argument("--speed", type=int, default=70, help="0-100")
    t.add_argument("--rainbow", type=int, default=0, help="rainbow mode 0-9")

    i = sub.add_parser("image", help="show an image or GIF")
    i.add_argument("path")
    i.add_argument("--fit", action="store_true", help="letterbox instead of crop")

    c = sub.add_parser("clock", help="built-in clock")
    c.add_argument("--style", type=int, default=1, help="0-8")
    c.add_argument("--12h", dest="h12", action="store_true")
    c.add_argument("--no-date", action="store_true")

    b = sub.add_parser("brightness", help="0-100")
    b.add_argument("level", type=int)

    sub.add_parser("on")
    sub.add_parser("off")
    sub.add_parser("info")

    a = p.parse_args()
    with Client(a.address) as d:
        if a.cmd == "text":
            d.send_text(a.text, color=a.color, bg_color=a.bg, animation=a.anim,
                        speed=a.speed, rainbow_mode=a.rainbow)
        elif a.cmd == "image":
            d.send_image(a.path, resize_method=ResizeMethod.FIT if a.fit else ResizeMethod.CROP)
        elif a.cmd == "clock":
            d.set_clock_mode(style=a.style, format_24=not a.h12, show_date=not a.no_date)
        elif a.cmd == "brightness":
            d.set_brightness(a.level)
        elif a.cmd in ("on", "off"):
            d.set_power(a.cmd == "on")
        elif a.cmd == "info":
            print(d.get_device_info())


if __name__ == "__main__":
    main()
