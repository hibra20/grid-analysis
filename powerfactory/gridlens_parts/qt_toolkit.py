def window_geometry(screen_width, screen_height, share=0.86, largest=(1480, 860)):
    """'WxH+X+Y' of the case manager: a share of the screen, at most `largest`, centred."""
    width = max(min(int(screen_width * share), largest[0]), min(900, screen_width))
    height = max(min(int(screen_height * share), largest[1]), min(600, screen_height))
    width, height = min(width, screen_width), min(height, screen_height)
    return '{}x{}+{}+{}'.format(width, height, max((screen_width - width) // 2, 0), max((screen_height - height) // 2 - 20, 0))


def minimum_window_size(screen_width, screen_height):
    """The smallest useful window, never larger than the screen."""
    return min(1000, screen_width), min(620, screen_height)


def column_widths(columns, width, flexible_share=0.6):
    """Pixel width per column for a table `width` wide; columns are (base width, stretches).

    Fixed columns keep their base width and stretching columns share the rest,
    but a stretching column never gets less than `flexible_share` of its base:
    when the table is too narrow for that, every column shrinks in proportion.
    The widths add up to `width`.
    """
    fixed = sum(base for base, stretch in columns if not stretch)
    flexible = sum(base for base, stretch in columns if stretch)
    least = flexible * flexible_share
    if not flexible or width >= fixed + least:
        spare = width - fixed
        widths = [int(spare * base / flexible) if stretch else base for base, stretch in columns] if flexible else \
            [int(width * base / max(fixed, 1)) for base, _ in columns]
    else:
        scale = width / float(fixed + least)
        widths = [int(base * (flexible_share if stretch else 1.0) * scale) for base, stretch in columns]
    widths[-1] += width - sum(widths)
    return widths


# Which PyQt the case manager loads: 'auto' reuses a binding PowerFactory already
# loaded, otherwise tries PyQt6 and then PyQt5. Two Qt versions never share a process.
QT_BINDING = 'auto'
QT_BINDINGS = ('PyQt6', 'PyQt5')
_QT = None
_QT_APPLICATION = None


class Theme:
    """Presentation tokens of the case manager only; no calculation or configuration default lives here.

    Calm slate surfaces, one deep blue for action and selection, amber only for
    warnings and red only for problems, so colour always carries the same meaning.
    """

    BACKGROUND, SURFACE, SUBTLE, ROW_ALT = '#F3F5F9', '#FFFFFF', '#F8FAFC', '#FAFBFD'
    BORDER, BORDER_STRONG, DIVIDER = '#E2E8F0', '#CBD5E1', '#EEF2F6'
    TEXT, MUTED, FAINT = '#0F172A', '#64748B', '#94A3B8'
    PRIMARY, PRIMARY_HOVER, PRIMARY_SOFT, SELECTED = '#1E40AF', '#1E3A8A', '#EEF3FF', '#DCE6FD'
    MASTHEAD, MASTHEAD_TEXT, MASTHEAD_MUTED = '#0B1F3A', '#F8FAFC', '#9FB3CC'
    SUCCESS, SUCCESS_SOFT = '#047857', '#D1FAE5'
    WARNING, WARNING_SOFT = '#B45309', '#FEF3C7'
    DANGER, DANGER_SOFT, DANGER_FIELD = '#B91C1C', '#FEE2E2', '#FFF5F5'
    NEUTRAL, NEUTRAL_SOFT = '#475569', '#F1F5F9'
    FIXED, OVERLAP, GAP = '#64748B', '#FEF0C3', '#EEF2F6'
    # Tone -> (text, background) of a status pill.
    TONES = {'success': (SUCCESS, SUCCESS_SOFT), 'warning': (WARNING, WARNING_SOFT), 'danger': (DANGER, DANGER_SOFT),
             'neutral': (NEUTRAL, NEUTRAL_SOFT), 'primary': (PRIMARY, PRIMARY_SOFT)}
    FONT_FAMILIES = ('Segoe UI', 'SF Pro Text', 'Helvetica Neue', 'Inter', 'DejaVu Sans')


# The tone of every status text a table shows as a pill.
STATUS_TONES = {
    'ready': 'success', 'not calculated': 'warning', 'excluded': 'neutral',
    'in simulated period': 'success', 'outside simulated period': 'neutral', 'Ignored in PowerFactory': 'warning',
    'error': 'danger', 'warning': 'warning',
}


def stylesheet(zoom=1.0, family='', images=None):
    """The Qt style sheet of the case manager at a display zoom; only presentation, never behaviour.

    `images` maps indicator names to image files (indicator_images); without them Qt draws its own.
    """
    t = Theme
    size = lambda points: '{:.1f}pt'.format(points * zoom)
    pixels = lambda value: '{}px'.format(max(1, round(value * zoom)))
    font = 'font-family: "{}";'.format(family) if family else ''
    return '''
    QDialog#OutageAssessmentCaseManager, QWidget#page, QWidget#scrollBody {{ background: {bg}; }}
    QWidget {{ color: {text}; font-size: {body}; {font} }}
    QFrame#masthead {{ background: {mast}; border: none; }}
    QLabel#brand {{ color: {mast_text}; font-size: {brand}; font-weight: 700; }}
    QLabel#version {{ color: {mast_muted}; border: 1px solid #23395B; border-radius: {r9}; padding: 1px 8px;
                      font-size: {small}; }}
    QLabel#pageTitle {{ color: {mast_text}; font-size: {title}; font-weight: 600; }}
    QLabel#pageHint {{ color: {mast_muted}; }}
    QPushButton#navTab {{ background: transparent; color: {mast_muted}; border: none; border-radius: {r8};
                          padding: {p6} {p16}; font-weight: 600; }}
    QPushButton#navTab:hover {{ background: #17304F; color: {mast_text}; }}
    QPushButton#navTab:checked {{ background: {surface}; color: {mast}; }}
    QFrame#card {{ background: {surface}; border: 1px solid {border}; border-radius: {r10}; }}
    QFrame#card QLabel, QFrame#card QCheckBox, QFrame#card QRadioButton {{ background: transparent; }}
    QLabel#cardTitle {{ font-size: {h}; font-weight: 600; }}
    QLabel#sectionTitle {{ font-weight: 600; }}
    QLabel#muted, QLabel#hint, QLabel#caption {{ color: {muted}; }}
    QLabel#caption {{ font-size: {small}; font-weight: 600; }}
    QLabel#hint {{ font-size: {small}; }}
    QLabel#problem {{ color: {danger}; font-size: {small}; }}
    QLabel#counter {{ color: {muted}; font-size: {small}; }}
    QLabel#counter[full="true"] {{ color: {danger}; font-weight: 600; }}
    QLabel#pill {{ border-radius: {r9}; padding: 1px 8px; font-size: {small}; font-weight: 600; }}
    QLabel#pill[tone="neutral"] {{ color: {neutral}; background: {neutral_soft}; }}
    QLabel#pill[tone="primary"] {{ color: {primary}; background: {primary_soft}; }}
    QLabel#pill[tone="warning"] {{ color: {warning}; background: {warning_soft}; }}
    QLabel#pill[tone="danger"] {{ color: {danger}; background: {danger_soft}; }}
    QLabel#pill[tone="success"] {{ color: {success}; background: {success_soft}; }}
    QFrame#inset {{ background: {primary_soft}; border: none; border-radius: {r8}; }}
    QLabel#insetTitle {{ color: {primary}; font-weight: 600; }}
    QFrame#legendSwatch {{ border: none; border-radius: {r3}; }}
    QFrame#footer {{ background: {surface}; border: none; border-top: 1px solid {border}; }}
    QPushButton {{ background: {surface}; border: 1px solid {border_strong}; border-radius: {r6};
                   padding: {p5} {p12}; }}
    QPushButton:hover {{ background: {subtle}; border-color: {primary}; color: {primary}; }}
    QPushButton:pressed {{ background: {selected}; }}
    QPushButton:focus {{ border-color: {primary}; }}
    QPushButton:disabled {{ color: {faint}; background: {subtle}; border-color: {border}; }}
    QPushButton#primary {{ background: {primary}; color: #FFFFFF; border: 1px solid {primary}; font-weight: 600;
                           padding: {p6} {p20}; }}
    QPushButton#primary:hover {{ background: {primary_hover}; border-color: {primary_hover}; color: #FFFFFF; }}
    QPushButton#primary:focus {{ border: 2px solid {mast}; }}
    QPushButton#ghost, QPushButton#statusLine {{ background: transparent; border: none; color: {primary};
                                                 padding: {p2} {p4}; }}
    QPushButton#ghost:hover {{ text-decoration: underline; }}
    QPushButton#statusLine {{ color: {muted}; text-align: left; font-size: {small}; }}
    QPushButton#statusLine[problem="true"] {{ color: {danger}; }}
    QPushButton#statusLine:hover {{ color: {primary}; }}
    QLineEdit, QComboBox {{ background: {surface}; border: 1px solid {border_strong}; border-radius: {r6};
                            padding: {p4} {p8}; selection-background-color: {selected}; selection-color: {text}; }}
    QLineEdit:focus, QComboBox:focus {{ border-color: {primary}; }}
    QLineEdit:disabled, QComboBox:disabled {{ background: {neutral_soft}; color: {muted}; border-color: {border}; }}
    QLineEdit[invalid="true"] {{ border-color: {danger}; background: {danger_field}; color: {danger}; }}
    QLineEdit#filter, QComboBox#filter {{ background: {surface}; border-color: {border}; border-radius: {r5};
                                          padding: {p2} {p6}; font-size: {small}; }}
    QLineEdit#description {{ background: transparent; border: 1px dashed transparent; color: {muted};
                             padding: {p2} {p4}; }}
    QLineEdit#description:hover {{ border-color: {border_strong}; }}
    QLineEdit#description:focus {{ background: {surface}; border: 1px solid {primary}; color: {text}; }}
    QComboBox QAbstractItemView {{ background: {surface}; border: 1px solid {border}; selection-background-color: {selected};
                                   selection-color: {text}; outline: none; }}
    QTableView {{ background: {surface}; border: none; gridline-color: transparent; outline: none;
                  selection-background-color: {selected}; selection-color: {text}; alternate-background-color: {row_alt}; }}
    QTableView::item {{ border-bottom: 1px solid {divider}; padding: 0 {p6}; }}
    QTableView::item:selected {{ background: {selected}; color: {text}; }}
    QHeaderView {{ background: {subtle}; border: none; }}
    QHeaderView::section {{ background: {subtle}; color: {muted}; border: none; border-bottom: 1px solid {border};
                            padding: {p4} {p8}; font-size: {small}; font-weight: 600; }}
    QHeaderView::section:hover {{ color: {text}; }}
    QScrollBar:vertical {{ background: transparent; width: {p10}; margin: 2px; }}
    QScrollBar:horizontal {{ background: transparent; height: {p10}; margin: 2px; }}
    QScrollBar::handle {{ background: {border_strong}; border-radius: {r4}; min-height: 24px; min-width: 24px; }}
    QScrollBar::handle:hover {{ background: {faint}; }}
    QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
    QScrollBar::add-page, QScrollBar::sub-page {{ background: none; }}
    QSplitter::handle {{ background: transparent; }}
    QSplitter::handle:hover {{ background: {selected}; border-radius: 2px; }}
    QCheckBox, QRadioButton {{ spacing: {p8}; padding: {p2} 0; }}
    QListWidget {{ background: {surface}; border: 1px solid {border}; border-radius: {r8}; padding: {p4}; outline: none; }}
    QListWidget::item {{ padding: {p4} {p6}; border-radius: {r4}; }}
    QListWidget::item:hover {{ background: {subtle}; }}
    QListWidget::item:selected {{ background: {selected}; color: {text}; }}
    QListWidget:disabled {{ background: {neutral_soft}; color: {muted}; }}
    QListWidget#settingsNav {{ background: transparent; border: none; padding: 0; }}
    QListWidget#settingsNav::item {{ padding: {p8} {p12}; margin: 1px 0; border-radius: {r6}; color: {neutral}; }}
    QListWidget#settingsNav::item:hover {{ background: #E8EDF4; }}
    QListWidget#settingsNav::item:selected {{ background: {surface}; color: {primary}; border: 1px solid {border}; }}
    QTextBrowser {{ background: {surface}; border: none; }}
    QScrollArea {{ background: transparent; border: none; }}
    QToolTip {{ background: {surface}; color: {text}; border: 1px solid {border}; padding: {p6}; }}
    '''.format(
        bg=t.BACKGROUND, surface=t.SURFACE, subtle=t.SUBTLE, row_alt=t.ROW_ALT, border=t.BORDER,
        border_strong=t.BORDER_STRONG, divider=t.DIVIDER, text=t.TEXT, muted=t.MUTED, faint=t.FAINT,
        primary=t.PRIMARY, primary_hover=t.PRIMARY_HOVER, primary_soft=t.PRIMARY_SOFT, selected=t.SELECTED,
        mast=t.MASTHEAD, mast_text=t.MASTHEAD_TEXT, mast_muted=t.MASTHEAD_MUTED, success=t.SUCCESS,
        success_soft=t.SUCCESS_SOFT, warning=t.WARNING, warning_soft=t.WARNING_SOFT, danger=t.DANGER,
        danger_soft=t.DANGER_SOFT, danger_field=t.DANGER_FIELD, neutral=t.NEUTRAL, neutral_soft=t.NEUTRAL_SOFT,
        body=size(10), small=size(9), h=size(11.5), title=size(13), brand=size(17), font=font,
        r3=pixels(3), r4=pixels(4), r5=pixels(5), r6=pixels(6), r8=pixels(8), r9=pixels(9), r10=pixels(10),
        p2=pixels(2), p4=pixels(4), p5=pixels(5), p6=pixels(6), p8=pixels(8), p10=pixels(10), p12=pixels(12),
        p16=pixels(16), p20=pixels(20)) + (_indicator_rules(images, pixels) if images else '')


def _indicator_rules(images, pixels):
    """Check boxes, radio buttons and combo-box arrows drawn from the theme's own images."""
    url = lambda name: 'url("{}")'.format(images[name].replace('\\', '/'))
    return '''
    QComboBox {{ padding-right: {p24}; }}
    QComboBox#filter {{ padding-right: {p14}; }}
    QComboBox#filter::drop-down {{ width: {p14}; }}
    QComboBox::drop-down {{ subcontrol-origin: padding; subcontrol-position: center right; width: {p20}; border: none;
                            background: transparent; }}
    QComboBox::down-arrow {{ image: {chevron}; width: {p10}; height: {p10}; }}
    QComboBox::down-arrow:disabled {{ image: {chevron_disabled}; }}
    QCheckBox::indicator, QListWidget::indicator, QRadioButton::indicator {{ width: {p16}; height: {p16}; }}
    QCheckBox::indicator:unchecked, QListWidget::indicator:unchecked {{ image: {check_off}; }}
    QCheckBox::indicator:checked, QListWidget::indicator:checked {{ image: {check_on}; }}
    QCheckBox::indicator:unchecked:disabled, QListWidget::indicator:unchecked:disabled {{ image: {check_off_disabled}; }}
    QCheckBox::indicator:checked:disabled, QListWidget::indicator:checked:disabled {{ image: {check_on_disabled}; }}
    QRadioButton::indicator:unchecked {{ image: {radio_off}; }}
    QRadioButton::indicator:checked {{ image: {radio_on}; }}
    '''.format(p10=pixels(10), p14=pixels(14), p16=pixels(16), p20=pixels(20), p24=pixels(24),
               **{name: url(name) for name in images})


def indicator_images(qt):
    """PNG files of the themed check boxes, radio buttons and arrows, drawn once at twice their size.

    A Qt style sheet takes images only from files, so they are written to the
    temporary folder; nothing is written into the project or the PowerFactory database.
    """
    QtCore, QtGui = qt.QtCore, qt.QtGui
    folder = os.path.join(tempfile.gettempdir(), 'outage_assessment_qt_' + hashlib.sha1(
        repr(sorted((key, value) for key, value in vars(Theme).items() if not key.startswith('_'))).encode('utf-8')
    ).hexdigest()[:10])
    os.makedirs(folder, exist_ok=True)
    side = 32
    colour = QtGui.QColor
    antialias = qt.enum('RenderHint.Antialiasing', QtGui.QPainter)
    no_pen = qt.enum('PenStyle.NoPen')
    round_cap = qt.enum('PenCapStyle.RoundCap')

    def check(fill, border, tick):
        def draw(painter):
            rect = QtCore.QRectF(2, 2, side - 4, side - 4)
            painter.setPen(QtGui.QPen(colour(border), 2.4) if border else no_pen)
            painter.setBrush(colour(fill))
            painter.drawRoundedRect(rect, 7, 7)
            if tick:
                pen = QtGui.QPen(colour(tick), 3.6)
                pen.setCapStyle(round_cap)
                pen.setJoinStyle(qt.enum('PenJoinStyle.RoundJoin'))
                painter.setPen(pen)
                path = QtGui.QPainterPath()
                path.moveTo(9, 16.5)
                path.lineTo(14, 21.5)
                path.lineTo(23.5, 11)
                painter.drawPath(path)
        return draw

    def radio(on):
        def draw(painter):
            painter.setPen(QtGui.QPen(colour(Theme.PRIMARY if on else Theme.BORDER_STRONG), 2.4))
            painter.setBrush(colour(Theme.SURFACE))
            painter.drawEllipse(QtCore.QRectF(2.5, 2.5, side - 5, side - 5))
            if on:
                painter.setPen(no_pen)
                painter.setBrush(colour(Theme.PRIMARY))
                painter.drawEllipse(QtCore.QRectF(9.5, 9.5, side - 19, side - 19))
        return draw

    def chevron(shade):
        def draw(painter):
            pen = QtGui.QPen(colour(shade), 3.2)
            pen.setCapStyle(round_cap)
            painter.setPen(pen)
            painter.drawPolyline(QtGui.QPolygonF([QtCore.QPointF(7, 12), QtCore.QPointF(16, 21), QtCore.QPointF(25, 12)]))
        return draw

    drawings = {
        'check_off': check(Theme.SURFACE, Theme.BORDER_STRONG, None),
        'check_on': check(Theme.PRIMARY, None, '#FFFFFF'),
        'check_off_disabled': check(Theme.NEUTRAL_SOFT, Theme.BORDER, None),
        'check_on_disabled': check(Theme.FAINT, None, '#FFFFFF'),
        'radio_off': radio(False), 'radio_on': radio(True),
        'chevron': chevron(Theme.MUTED), 'chevron_disabled': chevron(Theme.FAINT),
    }
    paths = {}
    for name, draw in drawings.items():
        path = os.path.join(folder, name + '.png')
        if not os.path.exists(path):
            image = QtGui.QImage(side, side, qt.enum('Format.Format_ARGB32_Premultiplied', QtGui.QImage))
            image.fill(qt.enum('GlobalColor.transparent'))
            painter = QtGui.QPainter(image)
            painter.setRenderHint(antialias)
            draw(painter)
            painter.end()
            image.save(path, 'PNG')
        paths[name] = path
    return paths


def tooltip_html(text):
    """Rich text so Qt wraps a long hover text instead of drawing one endless line."""
    import html
    return '<qt>' + html.escape(text).replace('\n', '<br>') + '</qt>' if text else ''


def _qt_enum(owner, path):
    """A Qt enum member by its scoped name ('AlignmentFlag.AlignLeft'); PyQt5 also knows the short name."""
    value = owner
    try:
        for part in path.split('.'):
            value = getattr(value, part)
        return value
    except AttributeError:
        return getattr(owner, path.split('.')[-1])


def _enum_int(value):
    """An enum member as int: PyQt6 enums carry .value, PyQt5 enums are ints."""
    return int(getattr(value, 'value', value))


def load_qt():
    """(binding, QtCore, QtGui, QtWidgets) of one PyQt binding; CaseManagerUnavailable when none can be loaded."""
    import importlib
    import sys
    if QT_BINDING not in ('auto',) + QT_BINDINGS:
        raise CaseManagerUnavailable("QT_BINDING must be 'auto', 'PyQt6' or 'PyQt5', not {!r}.".format(QT_BINDING))
    loaded = {name for name in QT_BINDINGS + ('PySide6', 'PySide2')
              if any(key == name or key.startswith(name + '.') for key in sys.modules)}
    if loaded & {'PySide6', 'PySide2'} or len(loaded) > 1:
        raise CaseManagerUnavailable('Qt bindings already loaded in this process: {}. The case manager does not load a '
                                     'second Qt version.'.format(', '.join(sorted(loaded))))
    if loaded and QT_BINDING != 'auto' and QT_BINDING not in loaded:
        raise CaseManagerUnavailable('{} is already loaded; QT_BINDING = {!r} would mix two Qt versions.'.format(
            next(iter(loaded)), QT_BINDING))
    candidates = sorted(loaded) if loaded else (list(QT_BINDINGS) if QT_BINDING == 'auto' else [QT_BINDING])
    for name in candidates:
        try:
            importlib.import_module(name)
        except ModuleNotFoundError as exc:
            if exc.name != name:
                raise CaseManagerUnavailable('{} is installed but a dependency is missing: {}'.format(name, exc)) from None
            continue
        try:
            modules = [importlib.import_module(name + '.' + part) for part in ('QtCore', 'QtGui', 'QtWidgets')]
        except (ImportError, OSError) as exc:
            raise CaseManagerUnavailable('{} could not be loaded: {}. Check the Python version, the architecture and '
                                         'the Qt installation.'.format(name, exc)) from None
        return (name,) + tuple(modules)
    import platform
    raise CaseManagerUnavailable('Neither PyQt6 nor PyQt5 is installed in the Python environment of PowerFactory '
                                 '(Python {}, {}).'.format(platform.python_version(), sys.prefix))


def qt_toolkit():
    """The loaded PyQt binding with the enums and widget classes of the case manager, built once per process."""
    global _QT
    if _QT is None:
        _QT = _build_qt_toolkit(*load_qt())
    return _QT


def _build_qt_toolkit(binding, QtCore, QtGui, QtWidgets):
    """Qt needs its base classes at class definition, so the small widget classes are defined after loading Qt."""
    import types
    Qt = QtCore.Qt
    enum = lambda path, owner=Qt: _qt_enum(owner, path)
    view = QtWidgets.QAbstractItemView
    roles = {name: _enum_int(enum('ItemDataRole.' + name)) for name in
             ('DisplayRole', 'EditRole', 'ToolTipRole', 'TextAlignmentRole', 'BackgroundRole', 'ForegroundRole',
              'UserRole')}
    align_left = enum('AlignmentFlag.AlignLeft') | enum('AlignmentFlag.AlignVCenter')
    align_centre = enum('AlignmentFlag.AlignCenter')
    keys = {name: _enum_int(enum('Key.Key_' + name)) for name in
            ('Delete', 'Backspace', 'Space', 'Return', 'Enter', 'Escape', 'F2')}
    events = {name: _enum_int(enum('Type.' + name, QtCore.QEvent)) for name in
              ('KeyPress', 'ToolTip', 'MouseButtonDblClick', 'Resize')}
    flags = types.SimpleNamespace(enabled=enum('ItemFlag.ItemIsEnabled'), selectable=enum('ItemFlag.ItemIsSelectable'),
                                  editable=enum('ItemFlag.ItemIsEditable'))
    antialias = enum('RenderHint.Antialiasing', QtGui.QPainter)
    no_pen = enum('PenStyle.NoPen')
    QShortcut = getattr(QtGui, 'QShortcut', None) or QtWidgets.QShortcut

    def colour(value):
        return QtGui.QColor(value)

    def is_key(event, *names):
        return _enum_int(event.key()) in {keys[name] for name in names}

    class KeyFilter(QtCore.QObject):
        """Keys of one widget: {key name: callback}; a callback returning False lets the key through."""

        def __init__(self, widget, mapping, guard=None):
            super().__init__(widget)
            self.mapping, self.guard = mapping, guard
            widget.installEventFilter(self)

        def eventFilter(self, obj, event):
            if _enum_int(event.type()) != events['KeyPress'] or (self.guard is not None and not self.guard()):
                return False
            if event.modifiers() & (enum('KeyboardModifier.ControlModifier') | enum('KeyboardModifier.AltModifier')):
                return False
            for name, callback in self.mapping.items():
                if is_key(event, *name.split('|')):
                    return callback() is not False
            return False

    class RowModel(QtCore.QAbstractTableModel):
        """The shown (key, cells) rows of a FilterTable; filtering and sorting happen before they arrive."""

        def __init__(self, table):
            super().__init__(table)
            self.table = table
            self.rows = []

        def rowCount(self, parent=QtCore.QModelIndex()):
            return 0 if parent.isValid() else len(self.rows)

        def columnCount(self, parent=QtCore.QModelIndex()):
            return 0 if parent.isValid() else len(self.table.columns)

        def headerData(self, section, orientation, role=roles['DisplayRole']):
            if _enum_int(role) == roles['DisplayRole'] and orientation == enum('Orientation.Horizontal'):
                return self.table.columns[section][1]
            return None

        def flags(self, index):
            result = flags.enabled | flags.selectable
            if index.isValid() and self.table.columns[index.column()][0] in self.table.editable:
                result |= flags.editable
            return result

        def data(self, index, role=roles['DisplayRole']):
            if not index.isValid():
                return None
            role = _enum_int(role)
            key, cells = self.rows[index.row()]
            value = cells[index.column()]
            if role in (roles['DisplayRole'], roles['EditRole']):
                if role == roles['EditRole'] and self.table.edit_text is not None:
                    return self.table.edit_text(key, index.column())
                return '' if value is None else str(value)
            if role == roles['ToolTipRole']:
                text = '' if value is None else str(value)
                return tooltip_html(text) if len(text) > 24 else None
            if role == roles['TextAlignmentRole']:
                return align_left
            if role == roles['UserRole']:
                return key
            if role == roles['BackgroundRole'] and self.table.tint is not None:
                tinted = self.table.tint(cells)
                return QtGui.QBrush(colour(tinted)) if tinted else None
            if role == roles['ForegroundRole'] and self.table.muted is not None and self.table.muted(cells):
                return QtGui.QBrush(colour(Theme.MUTED))
            return None

        def setData(self, index, value, role=roles['EditRole']):
            if _enum_int(role) != roles['EditRole'] or self.table.on_edit is None:
                return False
            key, _ = self.rows[index.row()]
            self.table.on_edit(key, index.column(), str(value))
            return True

        def replace(self, rows):
            self.beginResetModel()
            self.rows = rows
            self.endResetModel()

    class PillDelegate(QtWidgets.QStyledItemDelegate):
        """A status cell as a small rounded pill whose colour says what the status means."""

        def paint(self, painter, option, index):
            text = index.data()
            if not text:
                QtWidgets.QStyledItemDelegate.paint(self, painter, option, index)
                return
            self.initStyleOption(option, index)
            option.text = ''
            style = option.widget.style() if option.widget is not None else QtWidgets.QApplication.style()
            style.drawControl(enum('ControlElement.CE_ItemViewItem', QtWidgets.QStyle), option, painter, option.widget)
            foreground, background = Theme.TONES[STATUS_TONES.get(text, 'neutral')]
            painter.save()
            painter.setRenderHint(antialias)
            metrics = QtGui.QFontMetrics(option.font)
            label = metrics.elidedText(text, enum('TextElideMode.ElideRight'), max(20, option.rect.width() - 28))
            width = metrics.horizontalAdvance(label) + 16
            height = metrics.height() + 4
            rect = QtCore.QRectF(option.rect.x() + 8, option.rect.center().y() - height / 2.0 + 0.5, width, height)
            painter.setPen(no_pen)
            painter.setBrush(colour(background))
            painter.drawRoundedRect(rect, height / 2.0, height / 2.0)
            font = QtGui.QFont(option.font)
            font.setWeight(enum('Weight.DemiBold', QtGui.QFont))
            painter.setFont(font)
            painter.setPen(colour(foreground))
            painter.drawText(rect, align_centre, label)
            painter.restore()

    class CheckDelegate(QtWidgets.QStyledItemDelegate):
        """A check box drawn in the theme: ticked (part of it), empty (free) or a 'fixed' pill (cannot be ticked)."""

        CHECKED = (MARK_IN_CASE, '\u2611')
        FIXED = (MARK_FIXED,)

        def paint(self, painter, option, index):
            value = index.data()
            self.initStyleOption(option, index)
            option.text = ''
            style = option.widget.style() if option.widget is not None else QtWidgets.QApplication.style()
            style.drawControl(enum('ControlElement.CE_ItemViewItem', QtWidgets.QStyle), option, painter, option.widget)
            painter.save()
            painter.setRenderHint(antialias)
            if value in self.FIXED:
                metrics = QtGui.QFontMetrics(option.font)
                width, height = metrics.horizontalAdvance('fixed') + 14, metrics.height() + 2
                rect = QtCore.QRectF(option.rect.x() + 8, option.rect.center().y() - height / 2.0 + 0.5, width, height)
                painter.setPen(no_pen)
                painter.setBrush(colour(Theme.NEUTRAL_SOFT))
                painter.drawRoundedRect(rect, height / 2.0, height / 2.0)
                painter.setPen(colour(Theme.NEUTRAL))
                painter.drawText(rect, align_centre, 'fixed')
            else:
                side = max(12, min(16, option.rect.height() - 12))
                rect = QtCore.QRectF(option.rect.x() + 10, option.rect.center().y() - side / 2.0 + 0.5, side, side)
                if value in self.CHECKED:
                    painter.setPen(no_pen)
                    painter.setBrush(colour(Theme.PRIMARY))
                    painter.drawRoundedRect(rect, 3.5, 3.5)
                    pen = QtGui.QPen(colour('#FFFFFF'), 2.0)
                    pen.setCapStyle(enum('PenCapStyle.RoundCap'))
                    pen.setJoinStyle(enum('PenJoinStyle.RoundJoin'))
                    painter.setPen(pen)
                    path = QtGui.QPainterPath()
                    path.moveTo(rect.left() + side * 0.24, rect.top() + side * 0.52)
                    path.lineTo(rect.left() + side * 0.43, rect.top() + side * 0.70)
                    path.lineTo(rect.left() + side * 0.77, rect.top() + side * 0.32)
                    painter.drawPath(path)
                else:
                    painter.setPen(QtGui.QPen(colour(Theme.BORDER_STRONG), 1.4))
                    painter.setBrush(colour(Theme.SURFACE))
                    painter.drawRoundedRect(rect.adjusted(0.5, 0.5, -0.5, -0.5), 3.5, 3.5)
            painter.restore()

    class FilterHeader(QtWidgets.QHeaderView):
        """The column headings with a filter input under each one, inside the header itself.

        The heading keeps its click-to-sort behaviour; the inputs follow column
        widths, resizing and horizontal scrolling, so a filter always stands under its column.
        """

        def __init__(self, table):
            super().__init__(enum('Orientation.Horizontal'), table.view)
            self.table = table
            self.inputs = []
            self.setSectionsClickable(True)
            self.setHighlightSections(False)
            self.setDefaultAlignment(align_left)
            self.sectionResized.connect(lambda *_args: self.place_inputs())
            self.sectionMoved.connect(lambda *_args: self.place_inputs())

        def label_height(self):
            return QtGui.QFontMetrics(self.font()).height() + round(12 * self.table.dialog.zoom)

        def input_height(self):
            return QtGui.QFontMetrics(self.font()).height() + round(14 * self.table.dialog.zoom)

        def sizeHint(self):
            hint = super().sizeHint()
            hint.setHeight(self.label_height() + self.input_height() + round(6 * self.table.dialog.zoom))
            return hint

        def paintSection(self, painter, rect, logical):
            painter.save()
            super().paintSection(painter, QtCore.QRect(rect.x(), rect.y(), rect.width(), self.label_height()), logical)
            painter.restore()

        def updateGeometries(self):
            super().updateGeometries()
            self.place_inputs()

        def viewportEvent(self, event):
            if _enum_int(event.type()) == events['ToolTip']:
                logical = self.logicalIndexAt(event.pos())
                if logical >= 0 and event.pos().y() <= self.label_height():
                    QtWidgets.QToolTip.showText(event.globalPos(), tooltip_html(self.table.heading_tip(logical)), self)
                    return True
            return super().viewportEvent(event)

        def place_inputs(self):
            top, height = self.label_height() + 1, self.input_height()
            for logical, widget in enumerate(self.inputs):
                x = self.sectionViewportPosition(logical)
                widget.setGeometry(x + 3, top, max(24, self.sectionSize(logical) - 6), height)
                widget.setVisible(not self.isSectionHidden(logical))

    class FilterTable(QtWidgets.QWidget):
        """A table whose header sorts on click and filters per column directly under it.

        `columns`: (id, heading, width, stretch, choices); choices None for text,
        else labels or (label, value) pairs. A text column filters by "contains"
        (any case), a column with choices by an exact value. Filtering and
        sorting change only what is shown, never the rows.
        """

        ALL = 'All'

        def __init__(self, dialog, columns, selection='extended', tips=None, empty_text='No entries',
                     check_column=None, pill_columns=(), editable=(), tint=None, muted=None):
            super().__init__()
            self.dialog = dialog
            self.columns = columns
            self.rows = []
            self.shown = None
            self.sort_column, self.descending = None, False
            self.empty_text = empty_text
            self.editable = set(editable)
            self.tint, self.muted = tint, muted
            self.on_edit = self.edit_text = None
            layout = QtWidgets.QVBoxLayout(self)
            layout.setContentsMargins(0, 0, 0, 0)
            layout.setSpacing(round(6 * dialog.zoom))
            self.frame = QtWidgets.QFrame()
            self.frame.setObjectName('tableFrame')
            self.frame.setStyleSheet('QFrame#tableFrame {{ border: 1px solid {}; border-radius: 8px; background: {}; }}'
                                     .format(Theme.BORDER, Theme.SURFACE))
            inner = QtWidgets.QVBoxLayout(self.frame)
            inner.setContentsMargins(1, 1, 1, 1)
            self.view = QtWidgets.QTableView()
            self.view.setFrameShape(enum('Shape.NoFrame', QtWidgets.QFrame))
            self.model = RowModel(self)
            self.header = FilterHeader(self)
            self.view.setHorizontalHeader(self.header)
            self.view.setModel(self.model)
            self.view.verticalHeader().hide()
            self.view.setShowGrid(False)
            self.view.setWordWrap(False)
            self.view.setAlternatingRowColors(True)
            self.view.setTextElideMode(enum('TextElideMode.ElideRight'))
            self.view.setSelectionBehavior(enum('SelectionBehavior.SelectRows', view))
            self.view.setSelectionMode(enum('SelectionMode.ExtendedSelection' if selection == 'extended'
                                            else 'SelectionMode.SingleSelection', view))
            self.view.setEditTriggers(enum('EditTrigger.DoubleClicked', view) | enum('EditTrigger.EditKeyPressed', view)
                                      if self.editable else enum('EditTrigger.NoEditTriggers', view))
            self.view.setHorizontalScrollMode(enum('ScrollMode.ScrollPerPixel', view))
            self.view.setVerticalScrollMode(enum('ScrollMode.ScrollPerPixel', view))
            self.view.horizontalScrollBar().valueChanged.connect(lambda *_args: self.header.place_inputs())
            inner.addWidget(self.view)
            layout.addWidget(self.frame, 1)
            self.header.sectionClicked.connect(self.toggle_sort)
            self.delegates = []
            for index, column in enumerate(columns):
                delegate = None
                if index == check_column:
                    delegate = CheckDelegate(self.view)
                elif column[0] in pill_columns:
                    delegate = PillDelegate(self.view)
                if delegate is not None:
                    self.view.setItemDelegateForColumn(index, delegate)
                    self.delegates.append(delegate)
            self.choice_values = []
            for index, (name, heading, _, _, choices) in enumerate(columns):
                if choices:
                    pairs = [item if isinstance(item, tuple) else (item, item) for item in choices]
                    widget = QtWidgets.QComboBox(self.header)
                    widget.addItems([self.ALL] + [label for label, _ in pairs])
                    widget.currentIndexChanged.connect(dialog.safe(self.render))
                    self.choice_values.append(dict(pairs))
                    hint = 'Shows only rows with this {}.'.format(heading)
                else:
                    widget = QtWidgets.QLineEdit(self.header)
                    widget.setPlaceholderText('Filter')
                    widget.setClearButtonEnabled(True)
                    widget.textChanged.connect(lambda *_args: self.timer.start())
                    KeyFilter(widget, {'Escape': lambda edit=widget: edit.clear() if edit.text() else False})
                    self.choice_values.append(None)
                    hint = 'Shows only rows whose {} contains this text (any case).'.format(heading)
                widget.setObjectName('filter')
                widget.setToolTip(tooltip_html(hint))
                self.header.inputs.append(widget)
            self.tips = tips or {}
            # Filter after a short pause so that typing stays responsive with many rows.
            self.timer = QtCore.QTimer(self)
            self.timer.setSingleShot(True)
            self.timer.setInterval(120)
            self.timer.timeout.connect(dialog.safe(self.render))
            footer = QtWidgets.QHBoxLayout()
            footer.setContentsMargins(2, 0, 0, 0)
            self.count = QtWidgets.QLabel('')
            self.count.setObjectName('counter')
            footer.addWidget(self.count)
            self.clear = QtWidgets.QPushButton('Clear filters')
            self.clear.setObjectName('ghost')
            self.clear.setCursor(enum('CursorShape.PointingHandCursor'))
            self.clear.clicked.connect(dialog.safe(self.clear_filters))
            self.clear.hide()
            footer.addWidget(self.clear)
            footer.addStretch(1)
            layout.addLayout(footer)
            self.empty = QtWidgets.QLabel(self.view.viewport())
            self.empty.setObjectName('muted')
            self.empty.setAlignment(align_centre)
            self.empty.setWordWrap(True)
            self.view.viewport().installEventFilter(self)
            self._widths = None
            self.apply_zoom()

        def apply_zoom(self):
            zoom = self.dialog.zoom
            self.view.verticalHeader().setDefaultSectionSize(round(32 * zoom))
            self.header.setMinimumHeight(self.header.sizeHint().height())
            self.header.setMaximumHeight(self.header.sizeHint().height())
            self.header.setMinimumSectionSize(round(40 * zoom))
            self._widths = None
            self.layout_columns()

        def layout_columns(self):
            """Stretching columns share the spare width; narrow panes scroll instead of squeezing every field."""
            width = self.view.viewport().width()
            if width <= 1:
                return
            zoom = self.dialog.zoom
            minimum = [round(max(50, min(base, 120 if stretch else 140)) * zoom) for _, _, base, stretch, _ in self.columns]
            widths = column_widths([(round(base * zoom), stretch) for _, _, base, stretch, _ in self.columns],
                                   max(width, sum(minimum)))
            widths = [max(value, least) for value, least in zip(widths, minimum)]
            if widths != self._widths:
                self._widths = widths
                for index, value in enumerate(widths):
                    self.header.resizeSection(index, value)
            self.header.place_inputs()

        def eventFilter(self, obj, event):
            if _enum_int(event.type()) == events['Resize']:
                self.empty.setGeometry(obj.rect().adjusted(12, 0, -12, 0))
                self.layout_columns()
            return False

        def heading_tip(self, logical):
            tip = self.tips.get(self.columns[logical][0])
            return (tip + '\n\n' if tip else '') + 'Click the heading to sort, click again to reverse.'

        def active_filters(self):
            filters = {}
            for index, widget in enumerate(self.header.inputs):
                choices = self.choice_values[index]
                if choices is None and widget.text().strip():
                    filters[index] = ('contains', widget.text().strip())
                elif choices is not None and widget.currentIndex() > 0:
                    text = widget.currentText()
                    filters[index] = ('equals', choices.get(text, text))
            return filters

        def set_rows(self, rows):
            rows = list(rows)
            if rows == self.rows and self.shown is not None:
                return  # nothing changed: keep the selection and the scroll position
            self.rows = rows
            self.render()

        def render(self):
            self.timer.stop()
            filters = self.active_filters()
            rows = filter_rows(self.rows, filters)
            if self.sort_column is not None:
                rows = sort_rows(rows, self.sort_column, self.descending)
            if rows != self.shown:
                keep, current = self.selection(), self.current()
                scroll = self.view.verticalScrollBar().value()
                self.model.replace(rows)
                self.shown = rows
                self.select(keep, current)
                self.view.verticalScrollBar().setValue(scroll)
            self.count.setText('{} of {} shown'.format(len(rows), len(self.rows)) if filters else
                               '{} {}'.format(len(rows), 'entry' if len(rows) == 1 else 'entries'))
            self.clear.setVisible(bool(filters))
            self.empty.setText('No matching entries' if filters else self.empty_text)
            self.empty.setVisible(not rows)
            self.empty.setGeometry(self.view.viewport().rect().adjusted(12, 0, -12, 0))
            if self.sort_column is None:
                self.header.setSortIndicatorShown(False)
            else:
                self.header.setSortIndicatorShown(True)
                self.header.setSortIndicator(self.sort_column, enum('SortOrder.DescendingOrder' if self.descending
                                                                    else 'SortOrder.AscendingOrder'))

        def row_of(self, key):
            for row, (item, _) in enumerate(self.model.rows):
                if str(item) == str(key):
                    return row
            return None

        def select(self, keys, current=None):
            model = self.view.selectionModel()
            model.clearSelection()
            command = enum('SelectionFlag.Select', QtCore.QItemSelectionModel) | \
                enum('SelectionFlag.Rows', QtCore.QItemSelectionModel)
            for key in keys:
                row = self.row_of(key)
                if row is not None:
                    model.select(self.model.index(row, 0), command)
            row = self.row_of(current) if current is not None else None
            if row is not None:
                model.setCurrentIndex(self.model.index(row, 0), enum('SelectionFlag.NoUpdate', QtCore.QItemSelectionModel))
                self.view.scrollTo(self.model.index(row, 0))

        def selection(self):
            rows = sorted({index.row() for index in self.view.selectionModel().selectedRows()})
            return tuple(str(self.model.rows[row][0]) for row in rows if row < len(self.model.rows))

        def current(self):
            index = self.view.currentIndex()
            return str(self.model.rows[index.row()][0]) if index.isValid() and index.row() < len(self.model.rows) else None

        def key_at(self, index):
            return str(self.model.rows[index.row()][0]) if index.isValid() and index.row() < len(self.model.rows) else None

        def toggle_sort(self, column):
            if self.sort_column == column:
                self.descending = not self.descending
            else:
                self.sort_column, self.descending = column, False
            self.render()

        def clear_filters(self):
            for index, widget in enumerate(self.header.inputs):
                widget.blockSignals(True)
                if self.choice_values[index] is None:
                    widget.clear()
                else:
                    widget.setCurrentIndex(0)
                widget.blockSignals(False)
            self.render()

        def focus_filter(self, column):
            widget = self.header.inputs[column]
            widget.setFocus()
            if hasattr(widget, 'selectAll'):
                widget.selectAll()

    class Timeline(QtWidgets.QWidget):
        """The case's planned outages as bars on one axis; long empty gaps are drawn short and hatched."""

        def __init__(self, dialog):
            super().__init__()
            self.dialog = dialog
            self.items, self.overlaps, self.bars = [], [], []
            self.setMouseTracking(True)

        def set_items(self, items, overlaps):
            self.items, self.overlaps = items, overlaps
            self.setMinimumHeight(self.wanted_height())
            self.update()

        def wanted_height(self):
            zoom = self.dialog.zoom
            if not self.items:
                return round(44 * zoom)
            return round((14 + 28 * len(self.items) + 30) * zoom)

        def sizeHint(self):
            return QtCore.QSize(480, self.wanted_height())

        def paintEvent(self, _event):
            zoom = self.dialog.zoom
            painter = QtGui.QPainter(self)
            painter.setRenderHint(antialias)
            painter.fillRect(self.rect(), colour(Theme.SURFACE))
            metrics = QtGui.QFontMetrics(self.font())
            self.bars = []
            if not self.items:
                painter.setPen(colour(Theme.MUTED))
                painter.drawText(self.rect().adjusted(4, 0, 0, 0), align_left,
                                 'No planned outage with a readable window in this case.')
                return
            width = max(self.width(), 320)
            label_width = round(min(190 * zoom, max(96 * zoom, width * 0.3)))
            row_height, top, right_pad = round(28 * zoom), round(8 * zoom), round(14 * zoom)
            position, breaks = timeline_scale([(start, end) for _, start, end, _ in self.items],
                                              width - label_width - right_pad)
            x = lambda moment: label_width + position(moment)
            bottom = top + row_height * len(self.items)
            for left, right in breaks:
                band = QtCore.QRectF(label_width + left, top - 4, right - left, bottom - top + 4)
                painter.fillRect(band, colour(Theme.GAP))
                painter.fillRect(band, QtGui.QBrush(colour(Theme.BORDER_STRONG), enum('BrushStyle.BDiagPattern')))
            for start, end in self.overlaps:
                painter.fillRect(QtCore.QRectF(x(start), top - 4, max(x(end) - x(start), 2), bottom - top + 4),
                                 colour(Theme.OVERLAP))
            for index, (name, start, end, kind) in enumerate(self.items):
                y = top + index * row_height
                if index:
                    painter.setPen(QtGui.QPen(colour(Theme.DIVIDER), 1))
                    painter.drawLine(0, y, width, y)
                painter.setPen(colour(Theme.TEXT))
                text = metrics.elidedText(name, enum('TextElideMode.ElideRight'), label_width - 16)
                painter.drawText(QtCore.QRectF(4, y, label_width - 12, row_height), align_left, text)
                left = x(start)
                bar = QtCore.QRectF(left, y + 6 * zoom, max(x(end) - left, 4), row_height - 12 * zoom)
                painter.setPen(no_pen)
                painter.setBrush(colour(Theme.PRIMARY if kind == 'case' else Theme.FIXED))
                painter.drawRoundedRect(bar, 4, 4)
                self.bars.append((bar.adjusted(-2, -4, 2, 4), name, start, end, kind))
            painter.setPen(QtGui.QPen(colour(Theme.BORDER_STRONG), 1))
            painter.drawLine(label_width, bottom + 3, width - right_pad, bottom + 3)
            painter.setPen(colour(Theme.MUTED))
            first = min(item[1] for item in self.items)
            last = max(item[2] for item in self.items)
            caption = QtCore.QRectF(label_width, bottom + 6, width - label_width - right_pad, metrics.height() + 4)
            painter.drawText(caption, enum('AlignmentFlag.AlignLeft') | enum('AlignmentFlag.AlignTop'),
                             _format_pf_time(first))
            painter.drawText(caption, enum('AlignmentFlag.AlignRight') | enum('AlignmentFlag.AlignTop'),
                             _format_pf_time(last))

        def event(self, event):
            if _enum_int(event.type()) == events['ToolTip']:
                point = event.pos()
                for rect, name, start, end, kind in self.bars:
                    if rect.contains(QtCore.QPointF(point)):
                        QtWidgets.QToolTip.showText(event.globalPos(), tooltip_html('{}\n{} to {}\n{}'.format(
                            name, _format_pf_time(start), _format_pf_time(end),
                            'Case outage' if kind == 'case' else 'Fixed background outage')), self)
                        return True
                QtWidgets.QToolTip.showText(event.globalPos(), tooltip_html(
                    'Planning windows only. Hatched bands compress long gaps; bar lengths across those gaps are not '
                    'to scale.'), self)
                return True
            return super().event(event)

    class Window(QtWidgets.QDialog):
        """The dialog window; closing and Escape go through the case manager's own cancel."""

        def __init__(self):
            super().__init__()
            self.on_reject = None

        def reject(self):
            if self.on_reject is not None:
                self.on_reject()
            else:
                super().reject()

        def done_now(self, code):
            QtWidgets.QDialog.done(self, code)

    return types.SimpleNamespace(
        binding=binding, QtCore=QtCore, QtGui=QtGui, QtWidgets=QtWidgets, Qt=Qt, enum=enum, roles=roles, keys=keys,
        QShortcut=QShortcut, KeyFilter=KeyFilter, FilterTable=FilterTable, Timeline=Timeline, Window=Window,
        colour=colour, align_left=align_left)


def qt_application(qt):
    """The QApplication of this process: PowerFactory's when it has one, else one created once and kept alive.

    The case manager never quits, restyles or replaces the host application.
    """
    import threading
    global _QT_APPLICATION
    app = qt.QtWidgets.QApplication.instance()
    if app is None:
        if threading.current_thread() is not threading.main_thread():
            raise CaseManagerUnavailable('Qt needs the GUI main thread. Start the ComPython directly from PowerFactory.')
        if qt.binding == 'PyQt5':
            for name in ('AA_EnableHighDpiScaling', 'AA_UseHighDpiPixmaps'):
                attribute = getattr(qt.Qt, name, None)
                if attribute is not None:
                    qt.QtCore.QCoreApplication.setAttribute(attribute, True)
        app = qt.QtWidgets.QApplication(['GridLens'])
    if not isinstance(app, qt.QtWidgets.QApplication):
        raise CaseManagerUnavailable('The Qt application of this process has no widget support.')
    if qt.QtCore.QThread.currentThread() != app.thread():
        raise CaseManagerUnavailable('The ComPython runs outside the Qt GUI thread. Start it directly from PowerFactory.')
    _QT_APPLICATION = app
    return app
