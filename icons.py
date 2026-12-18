"""
Everstory - icons.

Small line icons drawn as inline SVG (so they work offline, need no extra
download and are allowed by the strict Content-Security-Policy). Use in
templates as:  {{ icon("heart") }}  or  {{ icon("heart", "is-large") }}
"""

from markupsafe import Markup, escape

_PATHS = {
    "logo": '<path d="M8 5h9M8 12h7M8 19h9M8 5v14" stroke-width="2.4"/>',
    "home": '<path d="M3 10.5 12 3l9 7.5V20a1 1 0 0 1-1 1h-5v-6H9v6H4a1 1 0 0 1-1-1z"/>',
    "search": '<circle cx="11" cy="11" r="7.5"/><path d="m21 21-4.3-4.3"/>',
    "plus": '<path d="M12 5v14M5 12h14"/>',
    "heart": '<path d="M20.8 4.6a5.5 5.5 0 0 0-7.8 0L12 5.7l-1-1.1a5.5 5.5 0 0 0-7.8 7.8l1 1.1L12 21.2l7.8-7.7 1-1.1a5.5 5.5 0 0 0 0-7.8z"/>',
    "user": '<path d="M19 21v-1.5a4.5 4.5 0 0 0-4.5-4.5h-5A4.5 4.5 0 0 0 5 19.5V21"/><circle cx="12" cy="7.5" r="4"/>',
    "calendar": '<rect x="3.5" y="4.5" width="17" height="16" rx="2.5"/><path d="M8 2.5v4M16 2.5v4M3.5 10h17"/>',
    "sparkles": '<path d="m12 3 1.9 5.1L19 10l-5.1 1.9L12 17l-1.9-5.1L5 10l5.1-1.9z"/><path d="M19 3v4M17 5h4M5 17v4M3 19h4"/>',
    "capsule": '<path d="M6 3h12M6 21h12M7 3v3.5a5 5 0 0 0 2 4l3 2.5-3 2.5a5 5 0 0 0-2 4V21M17 3v3.5a5 5 0 0 1-2 4L12 13l3 2.5a5 5 0 0 1 2 4V21"/>',
    "settings": '<path d="M4 6h9M17 6h3M4 12h3M11 12h9M4 18h11M19 18h1"/><circle cx="15" cy="6" r="2"/><circle cx="9" cy="12" r="2"/><circle cx="17" cy="18" r="2"/>',
    "menu": '<path d="M4 9h16M4 15h16"/>',
    "more": '<circle cx="5" cy="12" r="1.3"/><circle cx="12" cy="12" r="1.3"/><circle cx="19" cy="12" r="1.3"/>',
    "back": '<path d="M19 12H5M12 19l-7-7 7-7"/>',
    "chevron": '<path d="m9 6 6 6-6 6"/>',
    "image": '<rect x="3.5" y="3.5" width="17" height="17" rx="3"/><circle cx="9" cy="9" r="1.6"/><path d="m20 15-4.5-4.5L6 20"/>',
    "video": '<rect x="2.5" y="5.5" width="13" height="13" rx="2.5"/><path d="m21.5 8.5-6 3.5 6 3.5z"/>',
    "mic": '<rect x="9" y="3" width="6" height="11" rx="3"/><path d="M5 11a7 7 0 0 0 14 0M12 18v3"/>',
    "edit": '<path d="M12 20h9M16.5 3.5a2.1 2.1 0 0 1 3 3L7 19l-4 1 1-4z"/>',
    "trash": '<path d="M4 7h16M10 11v6M14 11v6M6 7l1 13a1 1 0 0 0 1 1h8a1 1 0 0 0 1-1l1-13M9 7V4h6v3"/>',
    "lock": '<rect x="4" y="10.5" width="16" height="10.5" rx="2.5"/><path d="M8 10.5V7.5a4 4 0 0 1 8 0v3"/>',
    "gift": '<path d="M20 12v9H4v-9M2.5 7.5h19V12h-19zM12 21V7.5M12 7.5H8a2.3 2.3 0 1 1 0-4.6C11 2.9 12 7.5 12 7.5zM12 7.5h4a2.3 2.3 0 1 0 0-4.6C13 2.9 12 7.5 12 7.5z"/>',
    "logout": '<path d="M9 21H5.5A1.5 1.5 0 0 1 4 19.5v-15A1.5 1.5 0 0 1 5.5 3H9M16 17l5-5-5-5M21 12H9"/>',
    "check": '<path d="m5 12.5 4.5 4.5L19 7.5"/>',
    "x": '<path d="M18 6 6 18M6 6l12 12"/>',
    "send": '<path d="M12 19V5M5.5 11.5 12 5l6.5 6.5"/>',
    "camera": '<path d="M3 8.5A1.5 1.5 0 0 1 4.5 7H8l1.5-2.5h5L16 7h3.5A1.5 1.5 0 0 1 21 8.5v9a1.5 1.5 0 0 1-1.5 1.5h-15A1.5 1.5 0 0 1 3 17.5z"/><circle cx="12" cy="13" r="3.8"/>',
    "shield": '<path d="M12 21.5s7.5-3.6 7.5-9.5V5.5L12 2.8 4.5 5.5V12c0 5.9 7.5 9.5 7.5 9.5z"/>',
    "wifi-off": '<path d="m2 2 20 20M8.5 16.1a5.5 5.5 0 0 1 7 0M12 20h.01M5 12.6a10.5 10.5 0 0 1 4.2-2.4M19 12.6a10.5 10.5 0 0 0-2.6-1.7M2 8.8a15 15 0 0 1 5-2.9M22 8.8A15 15 0 0 0 12 5.5"/>',
    "device": '<rect x="6" y="2.5" width="12" height="19" rx="2.5"/><path d="M11 18.5h2"/>',
    "mail": '<rect x="3" y="5" width="18" height="14" rx="2.5"/><path d="m3.5 7 8.5 6 8.5-6"/>',
    "clock": '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
    "bot": '<rect x="4" y="8" width="16" height="12" rx="3.5"/><path d="M12 8V4M9 13.5v1M15 13.5v1"/><circle cx="12" cy="3.5" r="1"/>',
    "info": '<circle cx="12" cy="12" r="9"/><path d="M12 11v5M12 8h.01"/>',
    "refresh": '<path d="M20 11a8 8 0 0 0-14.5-4M4 4v4h4M4 13a8 8 0 0 0 14.5 4M20 20v-4h-4"/>',
}


def icon(name, css_class=""):
    """Return an inline <svg> for `name` (empty string for unknown names)."""

    body = _PATHS.get(name)

    if body is None:
        return Markup("")

    return Markup(
        '<svg class="icon icon-{name} {css}" viewBox="0 0 24 24" '
        'fill="none" stroke="currentColor" stroke-width="1.8" '
        'stroke-linecap="round" stroke-linejoin="round" '
        'aria-hidden="true" focusable="false">{body}</svg>'
    ).format(name=escape(name), css=escape(css_class), body=Markup(body))
