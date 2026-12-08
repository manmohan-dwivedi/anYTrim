"""Visual design: two palettes and one stylesheet.

Design intent -- quiet, flat, legible, with one loud spot:
  * the brand red (and the website's orange) is the accent, used for the
    primary action, selection and the hero feature
  * red-to-orange gradients only on the primary button, progress and the
    hero card; everything else is flat with 1px borders, no shadows
  * an 8px spacing grid, 8px corner radius
  * generous row height in tables so dense format lists stay scannable
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Palette:
    bg: str
    surface: str
    surface_alt: str
    border: str
    border_strong: str
    text: str
    muted: str
    faint: str
    disabled: str
    accent: str
    accent_hover: str
    accent2: str        # the orange end of the brand gradient
    brand: str          # the red in "anYTrim" -- logo only, never UI chrome
    accent_text: str
    success: str
    warning: str
    danger: str
    selection: str


# Secondary text carries a lot of this interface (hints, status lines, the
# delete dialog's explanation), so `muted` and `faint` are held at roughly
# 7:1 and 5:1 against `surface`. The old faint sat near 2.6:1 and was barely
# legible. `disabled` is separate, so brighter body text does not make
# greyed-out controls look live.
DARK = Palette(
    bg="#0f1115",
    surface="#161922",
    surface_alt="#1b1f2a",
    border="#242836",
    border_strong="#323749",
    text="#e8eaf0",
    muted="#a7adbe",
    faint="#8d94a6",
    disabled="#565c6b",
    accent="#ff4559",
    accent_hover="#ff6374",
    accent2="#ff9a4d",
    brand="#ff3d5a",
    accent_text="#ffffff",
    success="#3ecf8e",
    warning="#e3b341",
    danger="#f2555a",
    selection="#3a1d25",
)

LIGHT = Palette(
    bg="#f7f8fa",
    surface="#ffffff",
    surface_alt="#f2f4f7",
    border="#e4e7ec",
    border_strong="#cfd4dc",
    text="#11131a",
    muted="#4b5465",
    faint="#636c7d",
    disabled="#a6adba",
    accent="#d61239",
    accent_hover="#b50d2f",
    accent2="#e4561b",
    brand="#d81238",
    accent_text="#ffffff",
    success="#12a673",
    warning="#b7791f",
    danger="#d92d20",
    selection="#ffe4e9",
)


def palette_for(theme: str) -> Palette:
    return LIGHT if theme == "light" else DARK


FONT_STACK = '"Segoe UI Variable Text", "Segoe UI", Inter, system-ui, sans-serif'
MONO_STACK = '"Cascadia Mono", "Consolas", ui-monospace, monospace'


def stylesheet(p: Palette) -> str:
    return f"""
* {{
    font-family: {FONT_STACK};
    font-size: 13px;
    color: {p.text};
}}

QWidget#Root {{
    background: {p.bg};
}}

/* A QDialog is a separate top-level window, so none of the page rules reach
   it. Without this it painted on Qt's default grey and the text sat at
   whatever contrast that happened to give. */
QDialog {{
    background: {p.bg};
    color: {p.text};
}}
QDialog QLabel {{ color: {p.text}; }}
QDialog QCheckBox {{ color: {p.text}; }}

/* ---------- header / nav ------------------------------------------- */

QWidget#Header {{
    background: {p.bg};
    border-bottom: 1px solid {p.border};
}}

QLabel#Brand {{
    font-size: 15px;
    font-weight: 600;
    letter-spacing: 0.2px;
}}

QLabel#BrandMark {{
    background: transparent;
}}

/* Weight is constant across states on purpose. Qt sizes these buttons from
   their sizeHint when the layout runs; switching to a bolder font on
   :checked makes the text wider than the box and clips the last glyph.
   Selection is signalled with colour and background instead. */
QPushButton#NavTab {{
    background: transparent;
    border: 1px solid transparent;
    border-radius: 6px;
    padding: 7px 14px;
    color: {p.muted};
    font-weight: 600;
}}
QPushButton#NavTab:hover {{
    background: {p.surface_alt};
    color: {p.text};
}}
QPushButton#NavTab:checked {{
    background: {p.surface};
    border-color: {p.border};
    color: {p.text};
}}

QPushButton#IconBtn {{
    background: transparent;
    border: 1px solid transparent;
    border-radius: 6px;
    padding: 6px 9px;
    color: {p.muted};
    font-size: 14px;
}}
QPushButton#IconBtn:hover {{
    background: {p.surface_alt};
    border-color: {p.border};
    color: {p.text};
}}

/* ---------- cards & sections ---------------------------------------- */

QFrame#Card {{
    background: {p.surface};
    border: 1px solid {p.border};
    border-radius: 10px;
}}

QFrame#Divider {{
    background: {p.border};
    max-height: 1px;
    border: none;
}}

QLabel#SectionLabel {{
    color: {p.muted};
    font-size: 11px;
    font-weight: 600;
    letter-spacing: 0.6px;
}}

QLabel#Title {{
    font-size: 16px;
    font-weight: 600;
}}

QLabel#Muted      {{ color: {p.muted}; }}
QLabel#Faint      {{ color: {p.faint}; font-size: 12px; }}
QLabel#Mono       {{ font-family: {MONO_STACK}; color: {p.muted}; font-size: 12px; }}
QLabel#StatOk     {{ color: {p.success}; font-weight: 600; }}
QLabel#StatWarn   {{ color: {p.warning}; font-weight: 600; }}
QLabel#StatErr    {{ color: {p.danger}; font-weight: 600; }}
QLabel#Thumb {{
    background: {p.surface_alt};
    border: 1px solid {p.border};
    border-radius: 8px;
}}

/* ---------- inputs --------------------------------------------------- */

QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox {{
    background: {p.surface};
    border: 1px solid {p.border_strong};
    border-radius: 8px;
    padding: 9px 11px;
    selection-background-color: {p.accent};
    selection-color: {p.accent_text};
}}
QLineEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus {{
    border-color: {p.accent};
}}
QLineEdit::placeholder {{ color: {p.faint}; }}
QLineEdit:disabled, QComboBox:disabled, QSpinBox:disabled, QDoubleSpinBox:disabled {{
    color: {p.disabled};
    background: {p.surface_alt};
}}

QLineEdit#UrlInput {{
    font-size: 14px;
    padding: 11px 13px;
}}

QComboBox::drop-down {{ border: none; width: 22px; }}
QComboBox QAbstractItemView {{
    background: {p.surface};
    border: 1px solid {p.border_strong};
    border-radius: 8px;
    padding: 4px;
    selection-background-color: {p.selection};
    selection-color: {p.text};
    outline: none;
}}

QSpinBox::up-button, QSpinBox::down-button,
QDoubleSpinBox::up-button, QDoubleSpinBox::down-button {{
    width: 16px;
    background: transparent;
    border: none;
}}

QCheckBox {{ spacing: 8px; padding: 3px 0; }}
QCheckBox::indicator {{
    width: 16px; height: 16px;
    border: 1px solid {p.border_strong};
    border-radius: 4px;
    background: {p.surface};
}}
QCheckBox::indicator:hover {{ border-color: {p.accent}; }}
QCheckBox::indicator:checked {{
    background: {p.accent};
    border-color: {p.accent};
    image: none;
}}

/* ---------- buttons -------------------------------------------------- */

QPushButton {{
    background: {p.surface};
    border: 1px solid {p.border_strong};
    border-radius: 8px;
    padding: 9px 16px;
    font-weight: 500;
}}
QPushButton:hover  {{ background: {p.surface_alt}; border-color: {p.accent}; }}
QPushButton:disabled {{ color: {p.disabled}; border-color: {p.border}; background: {p.surface_alt}; }}

QPushButton#Primary {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
                                stop:0 {p.accent}, stop:1 {p.accent2});
    border: 1px solid {p.accent};
    color: {p.accent_text};
    font-weight: 600;
    padding: 10px 22px;
}}
QPushButton#Primary:hover  {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
                                stop:0 {p.accent_hover}, stop:1 {p.accent2});
    border-color: {p.accent_hover};
}}
QPushButton#Primary:disabled {{
    background: {p.surface_alt};
    border-color: {p.border};
    color: {p.disabled};
}}

QPushButton#Ghost {{
    background: transparent;
    border: 1px solid {p.border_strong};
    padding: 7px 13px;
}}
QPushButton#Ghost:hover {{ background: {p.surface_alt}; }}

QPushButton#Danger {{ color: {p.danger}; }}
QPushButton#Danger:hover {{ border-color: {p.danger}; background: {p.surface_alt}; }}

/* Segmented mode switch */
/* The border must exist in BOTH states. If the unchecked state has
   `border: none`, checking a button adds 2px of border and the content box
   shrinks, which elides the label ("Video + Audio" -> "Video + Audic"). */
QPushButton#Seg {{
    background: transparent;
    border: 1px solid transparent;
    border-radius: 7px;
    padding: 8px 18px;
    color: {p.muted};
    font-weight: 500;
}}
QPushButton#Seg:hover   {{ color: {p.text}; }}
QPushButton#Seg:checked {{
    background: {p.surface};
    color: {p.text};
    border-color: {p.border};
}}
QFrame#SegWrap {{
    background: {p.surface_alt};
    border: 1px solid {p.border};
    border-radius: 9px;
}}

/* ---------- hero: the Vertical clips card -------------------------- */

/* Alpha washes, so one rule tints both themes. */
QFrame#Hero {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
        stop:0 rgba(255, 69, 89, 38), stop:1 rgba(255, 154, 77, 12));
    border: 1px solid rgba(255, 69, 89, 120);
    border-radius: 12px;
}}
QFrame#Hero QLabel {{ background: transparent; }}
QLabel#HeroTitle {{
    font-size: 17px;
    font-weight: 700;
}}
QFrame#Hero QLabel#Badge {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
                                stop:0 {p.accent}, stop:1 {p.accent2});
    color: #ffffff;
    border-radius: 9px;
    padding: 2px 9px;
    font-size: 11px;
    font-weight: 700;
    letter-spacing: 0.5px;
}}
QFrame#Hero QLabel#HeroWarn {{
    color: {p.accent};
    background: rgba(255, 69, 89, 26);
    border: 1px solid rgba(255, 69, 89, 90);
    border-left: 3px solid {p.accent};
    border-radius: 7px;
    padding: 8px 11px;
    font-weight: 600;
}}

/* The Vertical side of the Clips mode switch: the hero, so it glows. */
QPushButton#SegOn {{
    background: transparent;
    border: 1px solid transparent;
    border-radius: 7px;
    padding: 8px 18px;
    color: {p.muted};
    font-weight: 600;
}}
QPushButton#SegOn:hover {{ color: {p.text}; }}
QPushButton#SegOn:checked {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
                                stop:0 {p.accent}, stop:1 {p.accent2});
    color: #ffffff;
    border-color: {p.accent};
}}

/* ---------- tables --------------------------------------------------- */

QTableWidget {{
    background: {p.surface};
    border: 1px solid {p.border};
    border-radius: 10px;
    gridline-color: transparent;
    outline: none;
}}
QTableWidget::item {{
    padding: 7px 10px;
    border: none;
    border-bottom: 1px solid {p.border};
}}
QTableWidget::item:hover {{
    background: {p.surface_alt};
}}
QTableWidget::item:selected {{
    background: {p.selection};
    color: {p.text};
}}

/* Groups the speed-cap spin box and its Apply button so the queue row's
   five controls read as "a setting" plus "actions", not one long strip. */
QFrame#CapBox {{
    background: {p.surface_alt};
    border: 1px solid {p.border};
    border-radius: 8px;
}}
QFrame#CapBox QDoubleSpinBox {{
    background: {p.surface};
    border: 1px solid {p.border};
}}
QFrame#CapBox QPushButton {{
    padding: 7px 12px;
}}
QTableWidget::item:focus {{ outline: none; }}

/* Check boxes drawn inside table cells are QTableWidget::indicator, not
   QCheckBox::indicator, so they need their own rule or they fall back to the
   unthemed native check mark. */
QTableWidget::indicator {{
    width: 15px; height: 15px;
    border: 1px solid {p.border_strong};
    border-radius: 4px;
    background: {p.surface};
}}
QTableWidget::indicator:hover {{ border-color: {p.accent}; }}
QTableWidget::indicator:checked {{
    background: {p.accent};
    border-color: {p.accent};
    image: none;
}}

QHeaderView::section {{
    background: {p.surface_alt};
    color: {p.muted};
    border: none;
    border-bottom: 1px solid {p.border};
    padding: 8px 10px;
    font-size: 11px;
    font-weight: 600;
    letter-spacing: 0.4px;
}}
QTableCornerButton::section {{
    background: {p.surface_alt};
    border: none;
}}

/* ---------- progress ------------------------------------------------- */

QProgressBar {{
    background: {p.surface_alt};
    border: none;
    border-radius: 4px;
    height: 6px;
    text-align: center;
    color: transparent;
}}
QProgressBar::chunk {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
                                stop:0 {p.accent}, stop:1 {p.accent2});
    border-radius: 4px;
}}
QProgressBar#Done::chunk    {{ background: {p.success}; }}
QProgressBar#Error::chunk   {{ background: {p.danger}; }}
QProgressBar#Paused::chunk  {{ background: {p.warning}; }}
QProgressBar#Stalled::chunk {{ background: {p.warning}; }}

/* ---------- sliders ------------------------------------------------ */

QSlider::groove:horizontal {{
    height: 4px;
    background: {p.border_strong};
    border-radius: 2px;
}}
QSlider::sub-page:horizontal {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
                                stop:0 {p.accent}, stop:1 {p.accent2});
    border-radius: 2px;
}}
QSlider::handle:horizontal {{
    background: #ffffff;
    border: 2px solid {p.accent};
    width: 10px;
    height: 10px;
    margin: -5px 0;
    border-radius: 7px;
}}
QSlider::handle:horizontal:hover {{ border-color: {p.accent2}; }}
QSlider::groove:horizontal:disabled {{ background: {p.border}; }}
QSlider::sub-page:horizontal:disabled {{ background: {p.border_strong}; }}

/* ---------- scroll --------------------------------------------------- */

/* A QScrollArea's viewport and the widget inside it get no background from
   the rules above, so they fall back to Qt's default — which paints near
   black. Invisible on the dark theme, but on light it turned every gap
   between queue cards into a black band. */
QScrollArea {{ background: transparent; border: none; }}
QScrollArea > QWidget {{ background: transparent; }}
QWidget#ScrollBody {{ background: transparent; }}
QScrollBar:vertical {{
    background: transparent; width: 10px; margin: 2px;
}}
QScrollBar::handle:vertical {{
    background: {p.border_strong};
    border-radius: 5px;
    min-height: 28px;
}}
QScrollBar::handle:vertical:hover {{ background: {p.faint}; }}
QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; width: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 2px; }}
QScrollBar::handle:horizontal {{
    background: {p.border_strong}; border-radius: 5px; min-width: 28px;
}}

/* ---------- misc ----------------------------------------------------- */

QToolTip {{
    background: {p.surface};
    color: {p.text};
    border: 1px solid {p.border_strong};
    border-radius: 6px;
    padding: 6px 8px;
}}

QPlainTextEdit {{
    background: {p.surface_alt};
    border: 1px solid {p.border};
    border-radius: 8px;
    font-family: {MONO_STACK};
    font-size: 12px;
    color: {p.muted};
    padding: 8px;
}}
"""
