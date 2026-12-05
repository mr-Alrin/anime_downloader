
from pyrogram.enums import ButtonStyle
from pyrogram.types import InlineKeyboardButton, InlineKeyboardMarkup

__all__ = [
    "btn",
    "primary_btn",
    "success_btn",
    "danger_btn",
    "default_btn",
    "kb",
]

_STYLE_MAP = {
    "primary": ButtonStyle.PRIMARY,
    "success": ButtonStyle.SUCCESS,
    "danger": ButtonStyle.DANGER,
    "default": ButtonStyle.DEFAULT,
}


def _resolve_style(style):
    if isinstance(style, ButtonStyle):
        return style
    return _STYLE_MAP.get(str(style).strip().lower(), ButtonStyle.DEFAULT)


def btn(text, callback_data=None, url=None, style="default", **kwargs):
    return InlineKeyboardButton(
        text=text,
        callback_data=callback_data,
        url=url,
        style=_resolve_style(style),
        **kwargs,
    )


def primary_btn(text, callback_data=None, url=None, **kwargs):
    return btn(text, callback_data=callback_data, url=url,
               style="primary", **kwargs)


def success_btn(text, callback_data=None, url=None, **kwargs):
    return btn(text, callback_data=callback_data, url=url,
               style="success", **kwargs)


def danger_btn(text, callback_data=None, url=None, **kwargs):
    return btn(text, callback_data=callback_data, url=url,
               style="danger", **kwargs)


def default_btn(text, callback_data=None, url=None, **kwargs):
    return btn(text, callback_data=callback_data, url=url,
               style="default", **kwargs)


def kb(rows):
    normalized = []
    for row in rows or []:
        if isinstance(row, InlineKeyboardButton):
            normalized.append([row])
        else:
            normalized.append(list(row))
    return InlineKeyboardMarkup(inline_keyboard=normalized)
