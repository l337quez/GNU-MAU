from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QPushButton, 
                               QLineEdit, QListWidget, QListWidgetItem, 
                               QMessageBox, QSplitter, QInputDialog, QLabel, QDialog,
                               QDialogButtonBox, QMenu, QCompleter, QComboBox, QFileDialog,
                               QSizePolicy, QApplication)
from PySide6.QtCore import Qt, Slot, QByteArray, QObject, QEvent, QTimer
import os
import json
from utils import (
    VisibleCheckBox, format_project_header, get_fa_icon,
    get_theme_tokens, is_monochrome_dark_theme, is_widget_dark,
)
from i18n import tr
from mindmap_builder import (
    MINDMAP_BRANCH_COLORS, MINDMAP_ROOT_COLOR, compute_mindmap_node_size
)

from qtpynodeeditor import (FlowScene, FlowView, DataModelRegistry, 
                            NodeDataModel, PortType, NodeDataType,
                            ConnectionPolicy)
from qtpynodeeditor.port import Port
from qtpynodeeditor.node_painter import NodePainter
from qtpynodeeditor.node_geometry import NodeGeometry
from qtpynodeeditor.connection_painter import ConnectionPainter
from qtpynodeeditor.connection_geometry import ConnectionGeometry
from qtpynodeeditor.connection_graphics_object import ConnectionGraphicsObject
from qtpy.QtGui import (QPolygonF, QPen, QPixmap, QColor, QImage, QPainter,
                        QPainterPath, QPainterPathStroker)
from qtpy.QtWidgets import QGraphicsObject
from qtpy.QtCore import QPointF, QSize, QRectF
import math
HAS_NODE_EDITOR = True

# --- Patch for Port Connection Policy ---
# This allows models to define policy for both input and output ports
def _fixed_port_connection_policy(self):
    attr_name = 'port_in_connection_policy' if self.port_type == PortType.input else 'port_out_connection_policy'
    val = getattr(self.model, attr_name, None)
    if val is not None:
        if hasattr(val, '__call__'):
            try: return val(self.index)
            except: pass
            try: return val()
            except: pass
        return val
    return ConnectionPolicy.one if self.port_type == PortType.input else ConnectionPolicy.many

Port.connection_policy = property(_fixed_port_connection_policy)

from qtpynodeeditor.connection import Connection
_original_conn_init = Connection.__init__

def _patched_conn_init(self, port_a, port_b=None, **kwargs):
    hidden_in_connections = []
    
    if port_a is not None and port_b is not None:
        in_port = port_a if port_a.port_type == PortType.input else port_b
    else:
        in_port = port_a if port_a and port_a.port_type == PortType.input else None

    if in_port is not None:
        try:
            policy = in_port.connection_policy
        except AttributeError:
            policy = ConnectionPolicy.one
            
        if policy == ConnectionPolicy.many:
            if hasattr(in_port, '_connections'):
                hidden_in_connections = list(in_port._connections)
                in_port._connections.clear()
                
    try:
        _original_conn_init(self, port_a, port_b, **kwargs)
    finally:
        if in_port is not None and hidden_in_connections:
            for c in hidden_in_connections:
                if c not in in_port._connections:
                    in_port._connections.append(c)
    if hasattr(self, "geometry") and self.geometry is not None:
        self.geometry._connection = self
        if not hasattr(self.geometry, "_route_offset"):
            self.geometry._route_offset = QPointF(0.0, 0.0)
        if not hasattr(self.geometry, "_route_mode"):
            self.geometry._route_mode = None

Connection.__init__ = _patched_conn_init

# --- Patch for qtpynodeeditor 0.3.3 / PySide6 MRO bug ---
def _fixed_node_data_model_init(self, style=None, parent=None, **kwargs):
    # This patch safely initializes QObject and avoids the object.__init__ TypeError
    try:
        if parent:
            QObject.__init__(self, parent)
        else:
            QObject.__init__(self)
    except TypeError:
        # Ignore cases where QObject is already initialized or doesn't accept the call
        pass
        
    if not hasattr(self, '_style'):
        if style is None:
            from qtpynodeeditor import style as style_module
            style = style_module.default_style
        self._style = style

NodeDataModel.__init__ = _fixed_node_data_model_init

# --- Patch for serialization to avoid recursion ---
def _fixed_flow_scene_getstate__(self):
    data = {
        "route_mode": getattr(self, "_route_mode", "bezier"),
        "nodes": [],
        "connections": [],
    }
    
    # Robust iteration over nodes
    nodes_source = self.nodes
    nodes_list = nodes_source.values() if isinstance(nodes_source, dict) else nodes_source
    
    for node in nodes_list:
        node_data = {
            "id": str(node.id),
            "name": node.model.name,
            "position": {"x": node.graphics_object.pos().x(), "y": node.graphics_object.pos().y()},
            "model_data": node.model.save() if hasattr(node.model, 'save') else {}
        }
        data["nodes"].append(node_data)
        
    for conn in self.connections:
        # Use ports directly to be extremely safe
        in_port, out_port = conn.ports
        if in_port and out_port and in_port.node and out_port.node:
            conn_data = {
                "out_id": str(out_port.node.id),
                "out_index": out_port.index,
                "in_id": str(in_port.node.id),
                "in_index": in_port.index
            }
            geom = getattr(conn, "geometry", None)
            offset = getattr(geom, "_route_offset", None) if geom else None
            if offset is not None and (abs(offset.x()) > 0.1 or abs(offset.y()) > 0.1):
                conn_data["offset"] = {"x": round(float(offset.x()), 2), "y": round(float(offset.y()), 2)}
            conn_mode = getattr(geom, "_route_mode", None) if geom else None
            if conn_mode in ("bezier", "orthogonal"):
                conn_data["route_mode"] = conn_mode
            data["connections"].append(conn_data)
    return data

def _debug_flow_scene_setstate(self, data):
    print("DEBUG: _debug_flow_scene_setstate called")
    self.clear_scene()
    self._route_mode = data.get("route_mode", "bezier")
    if self._route_mode not in ("bezier", "orthogonal"):
        self._route_mode = "bezier"
    node_map = {}
    
    # Restore nodes
    for node_data in data.get("nodes", []):
        model = self.registry.create(node_data["name"])
        if model:
            node = self.create_node(model)
            node.graphics_object.setPos(QPointF(node_data["position"]["x"], node_data["position"]["y"]))
            target_model = node.model
            if hasattr(target_model, 'restore'):
                target_model.restore(node_data.get("model_data", {}))
            node.geometry.recalculate_size()
            node.graphics_object.set_geometry_changed()
            node.graphics_object.update()
            node_map[node_data["id"]] = node
            
    # Restore connections
    for conn_data in data.get("connections", []):
        out_node = node_map.get(conn_data["out_id"])
        in_node = node_map.get(conn_data["in_id"])
        if out_node and in_node:
            try:
                # Defensive port retrieval
                def get_ports(node, p_type):
                    state = node.state
                    # Try output_ports/input_ports properties (generators in newer versions)
                    attr = "output_ports" if p_type == PortType.output else "input_ports"
                    val = getattr(state, attr, None)
                    if val is not None:
                        if not hasattr(val, '__call__'):
                            return list(val)
                        else:
                            return list(val())
                    
                    # Fallback to ports() method/property
                    p_attr = getattr(state, "ports", None)
                    if p_attr is not None:
                        if hasattr(p_attr, '__call__'):
                            try: return list(p_attr(p_type))
                            except: pass
                        return [p for p in p_attr if p.port_type == p_type]
                    return []

                outs = get_ports(out_node, PortType.output)
                ins = get_ports(in_node, PortType.input)
                
                if conn_data["out_index"] < len(outs) and conn_data["in_index"] < len(ins):
                    conn = self.create_connection(port_a=outs[conn_data["out_index"]], 
                                                  port_b=ins[conn_data["in_index"]])
                    if conn and getattr(conn, "geometry", None):
                        off = conn_data.get("offset")
                        if isinstance(off, dict):
                            conn.geometry._route_offset = QPointF(float(off.get("x", 0.0)), float(off.get("y", 0.0)))
                        conn_mode = conn_data.get("route_mode")
                        if conn_mode in ("bezier", "orthogonal"):
                            conn.geometry._route_mode = conn_mode
                        conn.graphics_object.set_geometry_changed()
                        conn.graphics_object.update()
                else:
                    print(f"Index out of range for connection: out {conn_data['out_index']}/{len(outs)}, in {conn_data['in_index']}/{len(ins)}")
            except Exception as e:
                print(f"Signature error in connection restoration: {e} (Type: {type(e)})")
                import traceback
                traceback.print_exc()

FlowScene.__getstate__ = _fixed_flow_scene_getstate__
FlowScene.__setstate__ = _debug_flow_scene_setstate

# --- Patch for Port Positioning in Diamond Nodes ---
_original_port_scene_position = NodeGeometry.port_scene_position

def _patched_port_scene_position(self, port_type, index, t=None):
    if self._model.name == "MindMapNode":
        if t is None:
            from qtpy.QtGui import QTransform
            t = QTransform()
        w, h = self.width, self.height
        if port_type == PortType.input:
            result = QPointF(0, h / 2) if index == 0 else QPointF(w, h / 2)
        else:
            result = QPointF(w, h / 2) if index == 0 else QPointF(0, h / 2)
        return t.map(result)
    if self._model.name == "DiamondNode":
        if t is None:
            from qtpy.QtGui import QTransform
            t = QTransform()
        
        # Position each of the 4 ports at one of the diamond corners
        w, h = self.width, self.height
        if port_type == PortType.input:
            if index == 0:
                result = QPointF(w/2, 0)      # Top Corner
            else:
                result = QPointF(0, h/2)      # Left Corner
        else:
            if index == 0:
                result = QPointF(w/2, h)      # Bottom Corner
            else:
                result = QPointF(w, h/2)      # Right Corner
        return t.map(result)
    return _original_port_scene_position(self, port_type, index, t)

NodeGeometry.port_scene_position = _patched_port_scene_position

# --- Experimental Patch for Port Shapes (Circles to Triangles) ---
def _patched_draw_connection_points(painter, geom, state, model, scene, node_style, connection_style):
    diameter = node_style.connection_point_diameter
    reduced_diameter = diameter * 0.6
    for port in state.ports:
        scene_pos = port.scene_position
        can_connect = port.can_connect
        port_type = port.port_type
        port_index = port.index
        data_type = port.data_type
        r = 1.0
        
        # Determine shape
        shape = 'circle'
        if hasattr(model, '_port_config'):
            shape = model._port_config.get(port_type, {}).get(port_index, {}).get('shape', 'circle')

        if state.is_reacting and can_connect and port_type == state.reacting_port_type:
            diff = geom.dragging_pos - scene_pos
            dist = math.sqrt(QPointF.dotProduct(diff, diff))
            registry = scene.registry
            dtype1, dtype2 = state.reacting_data_type, data_type
            if port_type != PortType.input:
                dtype2, dtype1 = dtype1, dtype2
            type_convertable = registry.get_type_converter(dtype1, dtype2) is not None
            if dtype1.id == dtype2.id or type_convertable:
                thres = 40.0
                r = ((2.0 - dist / thres) if dist < thres else 1.0)
            else:
                thres = 80.0
                r = ((dist / thres) if dist < thres else 1.0)
        
        color = connection_style.get_normal_color(data_type.id) if connection_style.use_data_defined_colors else node_style.connection_point_color
        painter.setBrush(color)
        painter.setPen(Qt.NoPen)
        size = reduced_diameter * r
        
        if shape == 'arrow':
            points = [QPointF(scene_pos.x() - size, scene_pos.y() - size),
                      QPointF(scene_pos.x() + size, scene_pos.y()),
                      QPointF(scene_pos.x() - size, scene_pos.y() + size)]
            painter.drawPolygon(QPolygonF(points))
        elif shape == 'many':
            # Y shape / Crows foot
            painter.setPen(QPen(color, 2))
            painter.drawLine(scene_pos.x() - size, scene_pos.y(), scene_pos.x() + size, scene_pos.y())
            painter.drawLine(scene_pos.x() + size, scene_pos.y(), scene_pos.x() - size, scene_pos.y() - size)
            painter.drawLine(scene_pos.x() + size, scene_pos.y(), scene_pos.x() - size, scene_pos.y() + size)
        else:
            painter.drawEllipse(scene_pos, size, size)

def _patched_draw_filled_connection_points(painter, geom, state, model, node_style, connection_style):
    diameter = node_style.connection_point_diameter
    for port in state.ports:
        if not port.connections: continue
        scene_pos = port.scene_position
        port_type = port.port_type
        port_index = port.index
        
        shape = 'circle'
        if hasattr(model, '_port_config'):
            shape = model._port_config.get(port_type, {}).get(port_index, {}).get('shape', 'circle')
            
        color = connection_style.get_normal_color(port.data_type.id) if connection_style.use_data_defined_colors else node_style.filled_connection_point_color
        painter.setPen(color)
        painter.setBrush(color)
        size = diameter * 0.4
        
        if shape == 'arrow':
            points = [QPointF(scene_pos.x() - size, scene_pos.y() - size),
                      QPointF(scene_pos.x() + size, scene_pos.y()),
                      QPointF(scene_pos.x() - size, scene_pos.y() + size)]
            painter.drawPolygon(QPolygonF(points))
        elif shape == 'many':
            painter.setPen(QPen(color, 2))
            painter.drawLine(scene_pos.x() - size, scene_pos.y(), scene_pos.x() + size, scene_pos.y())
            painter.drawLine(scene_pos.x() + size, scene_pos.y(), scene_pos.x() - size, scene_pos.y() - size)
            painter.drawLine(scene_pos.x() + size, scene_pos.y(), scene_pos.x() - size, scene_pos.y() + size)
        else:
            painter.drawEllipse(scene_pos, size, size)

NodePainter.draw_connection_points = staticmethod(_patched_draw_connection_points)
NodePainter.draw_filled_connection_points = staticmethod(_patched_draw_filled_connection_points)

# --- Patch for Connection Line Styles, Smart Routing & Interactive Dragging ---
def _get_effective_route_mode(geom, connection=None) -> str:
    mode = getattr(geom, "_route_mode", None)
    if mode in ("bezier", "orthogonal"):
        return mode
    conn = connection or getattr(geom, "_connection", None)
    if conn is not None:
        cgo = getattr(conn, "graphics_object", None)
        scene = getattr(cgo, "_scene", None) if cgo is not None else None
        scene_mode = getattr(scene, "_route_mode", None)
        if scene_mode in ("bezier", "orthogonal"):
            return scene_mode
    return "bezier"


def _rounded_polyline_path(points: list[QPointF], radius: float = 10.0) -> QPainterPath:
    path = QPainterPath(points[0])
    if len(points) < 2:
        return path
    if len(points) == 2:
        path.lineTo(points[1])
        return path

    for i in range(1, len(points) - 1):
        p_prev = points[i - 1]
        p_curr = points[i]
        p_next = points[i + 1]

        v1 = QPointF(p_curr.x() - p_prev.x(), p_curr.y() - p_prev.y())
        v2 = QPointF(p_next.x() - p_curr.x(), p_next.y() - p_curr.y())
        len1 = math.hypot(v1.x(), v1.y())
        len2 = math.hypot(v2.x(), v2.y())
        if len1 < 1e-3 or len2 < 1e-3:
            path.lineTo(p_curr)
            continue

        r = min(radius, len1 * 0.45, len2 * 0.45)
        entry = QPointF(p_curr.x() - (v1.x() / len1) * r, p_curr.y() - (v1.y() / len1) * r)
        exit_pt = QPointF(p_curr.x() + (v2.x() / len2) * r, p_curr.y() + (v2.y() / len2) * r)
        path.lineTo(entry)
        path.quadTo(p_curr, exit_pt)

    path.lineTo(points[-1])
    return path


def _build_connection_path(geom, connection=None) -> tuple[QPainterPath, QPointF]:
    """Construye el trazado (curvo u ortogonal) considerando desplazamiento manual y devolviendo (path, handle_pt)."""
    conn = connection or getattr(geom, "_connection", None)
    source, sink = geom.source, geom.sink
    requires_port = bool(conn and getattr(conn, "requires_port", False))
    offset = QPointF(0.0, 0.0) if requires_port else getattr(geom, "_route_offset", QPointF(0.0, 0.0))

    out_node = conn.get_node(PortType.output) if conn else None
    in_node = conn.get_node(PortType.input) if conn else None
    is_mindmap_conn = bool(
        (out_node and getattr(out_node.model, "name", "") == "MindMapNode")
        or (in_node and getattr(in_node.model, "name", "") == "MindMapNode")
    )
    mode = _get_effective_route_mode(geom, conn)

    if mode == "orthogonal" and not requires_port:
        out_dir = 1.0
        in_dir = -1.0
        if is_mindmap_conn and conn is not None:
            if conn.get_port_index(PortType.output) == 1:
                out_dir = -1.0
            if conn.get_port_index(PortType.input) == 1:
                in_dir = 1.0

        dx = (sink.x() - source.x()) * out_dir
        if dx >= 0.0 and abs(offset.y()) <= 8.0 and (dx >= 20.0 or abs(sink.y() - source.y()) < 20.0):
            mid_x = (source.x() + sink.x()) * 0.5 + offset.x()
            pts = [source, QPointF(mid_x, source.y()), QPointF(mid_x, sink.y()), sink]
            handle = QPointF(mid_x, (source.y() + sink.y()) * 0.5)
        else:
            stub = 24.0
            out_x = source.x() + out_dir * stub
            in_x = sink.x() + in_dir * stub
            detour_y = (source.y() + sink.y()) * 0.5 + offset.y()
            if dx < 0.0 and abs(sink.y() - source.y()) < 24.0 and abs(offset.y()) < 1.0:
                detour_y -= 56.0
            pts = [
                source,
                QPointF(out_x, source.y()),
                QPointF(out_x, detour_y),
                QPointF(in_x, detour_y),
                QPointF(in_x, sink.y()),
                sink,
            ]
            handle = QPointF((out_x + in_x) * 0.5, detour_y)
        return _rounded_polyline_path(pts, radius=10.0), handle

    if is_mindmap_conn:
        dx = max(18.0, abs(sink.x() - source.x()) * 0.48)
        dir_sign = 1.0 if sink.x() >= source.x() else -1.0
        c1 = QPointF(source.x() + dir_sign * dx, source.y())
        c2 = QPointF(sink.x() - dir_sign * dx, sink.y())
    else:
        x_dist = sink.x() - source.x()
        if x_dist >= 12.0:
            dx = max(36.0, min(180.0, x_dist * 0.5))
            c1 = QPointF(source.x() + dx, source.y())
            c2 = QPointF(sink.x() - dx, sink.y())
        else:
            dx = max(44.0, min(130.0, 44.0 + abs(x_dist) * 0.25))
            y_diff = sink.y() - source.y()
            vy = -44.0 if abs(y_diff) < 52.0 else (24.0 if y_diff > 0 else -24.0)
            c1 = QPointF(source.x() + dx, source.y() + vy)
            c2 = QPointF(sink.x() - dx, sink.y() - vy)

    # Escala 4/3 para que B(0.5) siga exactamente el cursor al arrastrar el conector
    c1 = QPointF(c1.x() + offset.x() * (4.0 / 3.0), c1.y() + offset.y() * (4.0 / 3.0))
    c2 = QPointF(c2.x() + offset.x() * (4.0 / 3.0), c2.y() + offset.y() * (4.0 / 3.0))
    cubic = QPainterPath(source)
    cubic.cubicTo(c1, c2, sink)
    return cubic, cubic.pointAtPercent(0.5)


def _patched_conn_bounding_rect(self) -> QRectF:
    path, _ = _build_connection_path(self)
    return path.boundingRect().adjusted(-18.0, -18.0, 18.0, 18.0)


ConnectionGeometry.bounding_rect = property(_patched_conn_bounding_rect)


def _patched_cubic_path(geom):
    path, _ = _build_connection_path(geom)
    return path


def _patched_get_painter_stroke(geom):
    path, _ = _build_connection_path(geom)
    stroker = QPainterPathStroker()
    stroker.setWidth(12.0)
    return stroker.createStroke(path)


def _patched_draw_normal_line(painter, connection, style):
    if connection.requires_port:
        return

    out_node = connection.get_node(PortType.output)
    in_node = connection.get_node(PortType.input)
    out_port_index = connection.get_port_index(PortType.output)
    is_mindmap_conn = bool(
        (out_node and getattr(out_node.model, "name", "") == "MindMapNode")
        or (in_node and getattr(in_node.model, "name", "") == "MindMapNode")
    )
    line_style = Qt.SolidLine
    if out_node and hasattr(out_node.model, '_port_config'):
        config = out_node.model._port_config.get(PortType.output, {}).get(out_port_index, {})
        style_name = config.get('line_style', 'solid')
        if style_name == 'dashed':
            line_style = Qt.DashLine
        elif style_name == 'dotted':
            line_style = Qt.DotLine

    normal_color = style.get_normal_color()
    if is_mindmap_conn:
        branch_hex = None
        if in_node and getattr(in_node.model, "name", "") == "MindMapNode":
            branch_hex = getattr(in_node.model, "_color", None)
        if not branch_hex and out_node and getattr(out_node.model, "name", "") == "MindMapNode":
            branch_hex = getattr(out_node.model, "_color", None)
        if branch_hex:
            normal_color = QColor(branch_hex)
    elif style.use_data_defined_colors:
        normal_color = style.get_normal_color(connection.data_type(PortType.output).id)

    geom = connection.geometry
    selected = connection.graphics_object.isSelected()
    p = QPen(normal_color)
    p.setWidthF(2.4 if is_mindmap_conn else style.line_width)
    p.setStyle(line_style)
    p.setCapStyle(Qt.RoundCap)
    p.setJoinStyle(Qt.RoundJoin)

    if selected:
        p.setColor(style.selected_color)
        if is_mindmap_conn:
            p.setWidthF(3.2)

    painter.setPen(p)
    painter.setBrush(Qt.NoBrush)

    path, handle_pt = _build_connection_path(geom, connection)
    painter.drawPath(path)

    # Indicador visual discreto para arrastrar el punto medio del conector
    if selected or getattr(geom, "hovered", False):
        painter.save()
        painter.setPen(QPen(QColor(get_theme_tokens()["accent"]), 2.0))
        painter.setBrush(QColor("#ffffff"))
        painter.drawEllipse(handle_pt, 5.0, 5.0)
        painter.restore()


import qtpynodeeditor.connection_painter as _cp_mod
_cp_mod.cubic_path = _patched_cubic_path
_cp_mod.draw_normal_line = _patched_draw_normal_line
ConnectionPainter.draw_normal_line = staticmethod(_patched_draw_normal_line)
ConnectionPainter.get_painter_stroke = staticmethod(_patched_get_painter_stroke)

_orig_cgo_mouse_press = ConnectionGraphicsObject.mousePressEvent
_orig_cgo_mouse_move = ConnectionGraphicsObject.mouseMoveEvent
_orig_cgo_mouse_release = ConnectionGraphicsObject.mouseReleaseEvent
_orig_cgo_hover_enter = ConnectionGraphicsObject.hoverEnterEvent
_orig_cgo_hover_leave = ConnectionGraphicsObject.hoverLeaveEvent


def _cgo_hover_enter(self, event):
    _orig_cgo_hover_enter(self, event)
    if not self._connection.requires_port:
        self.setCursor(Qt.OpenHandCursor)


def _cgo_hover_leave(self, event):
    _orig_cgo_hover_leave(self, event)
    self.unsetCursor()


def _cgo_mouse_press(self, event):
    if not self._connection.requires_port and event.button() == Qt.LeftButton:
        self._route_drag_active = True
        self._route_drag_moved = False
        self._route_drag_start_scene = event.scenePos()
        self._route_drag_start_offset = QPointF(getattr(self._geometry, "_route_offset", QPointF(0.0, 0.0)))
        self.setCursor(Qt.ClosedHandCursor)
        _orig_cgo_mouse_press(self, event)
        event.accept()
        return
    self._route_drag_active = False
    _orig_cgo_mouse_press(self, event)


def _cgo_mouse_move(self, event):
    if getattr(self, "_route_drag_active", False):
        delta = event.scenePos() - self._route_drag_start_scene
        if delta.manhattanLength() > 3.0 or getattr(self, "_route_drag_moved", False):
            self._route_drag_moved = True
            self.prepareGeometryChange()
            self._geometry._route_offset = self._route_drag_start_offset + delta
            self.update()
        event.accept()
        return
    _orig_cgo_mouse_move(self, event)


def _cgo_mouse_release(self, event):
    if getattr(self, "_route_drag_active", False):
        self._route_drag_active = False
        self.setCursor(Qt.OpenHandCursor)
        QGraphicsObject.mouseReleaseEvent(self, event)
        if getattr(self, "_route_drag_moved", False):
            cb = getattr(self._scene, "_route_save_callback", None)
            if callable(cb):
                cb()
        event.accept()
        return
    _orig_cgo_mouse_release(self, event)


def _cgo_mouse_double_click(self, event):
    if not self._connection.requires_port and event.button() == Qt.LeftButton:
        self.prepareGeometryChange()
        self._geometry._route_offset = QPointF(0.0, 0.0)
        self.update()
        cb = getattr(self._scene, "_route_save_callback", None)
        if callable(cb):
            cb()
        event.accept()
        return
    QGraphicsObject.mouseDoubleClickEvent(self, event)


def _cgo_context_menu(self, event):
    if self._connection.requires_port:
        return
    menu = QMenu()
    curr_mode = _get_effective_route_mode(self._geometry, self._connection)

    curve_act = menu.addAction(tr("conn_style_curve", "Curved Path"))
    curve_act.setCheckable(True)
    curve_act.setChecked(curr_mode == "bezier")

    ortho_act = menu.addAction(tr("conn_style_ortho", "Orthogonal Path"))
    ortho_act.setCheckable(True)
    ortho_act.setChecked(curr_mode == "orthogonal")

    reset_act = menu.addAction(tr("conn_reset_route", "Reset Connector Path"))
    menu.addSeparator()
    delete_act = menu.addAction(tr("conn_delete", "Delete Connection"))

    chosen = menu.exec(event.screenPos())
    if chosen == curve_act:
        self.prepareGeometryChange()
        self._geometry._route_mode = "bezier"
        self.update()
    elif chosen == ortho_act:
        self.prepareGeometryChange()
        self._geometry._route_mode = "orthogonal"
        self.update()
    elif chosen == reset_act:
        self.prepareGeometryChange()
        self._geometry._route_offset = QPointF(0.0, 0.0)
        self._geometry._route_mode = None
        self.update()
    elif chosen == delete_act:
        self._scene.delete_connection(self._connection)
        return
    else:
        return

    cb = getattr(self._scene, "_route_save_callback", None)
    if callable(cb):
        cb()


ConnectionGraphicsObject.hoverEnterEvent = _cgo_hover_enter
ConnectionGraphicsObject.hoverLeaveEvent = _cgo_hover_leave
ConnectionGraphicsObject.mousePressEvent = _cgo_mouse_press
ConnectionGraphicsObject.mouseMoveEvent = _cgo_mouse_move
ConnectionGraphicsObject.mouseReleaseEvent = _cgo_mouse_release
ConnectionGraphicsObject.mouseDoubleClickEvent = _cgo_mouse_double_click
ConnectionGraphicsObject.contextMenuEvent = _cgo_context_menu

_original_paint = NodePainter.paint

def _patched_paint(painter, node, scene, node_style, connection_style):
    model = node.model
    geom = node.geometry
    if model.name == "GroupNode":
        state = node.state
        
        width, height = geom.size.width(), geom.size.height()
        rect = QRectF(0, 0, width, height)
        
        # Slightly transparent background so it looks like a colored zone
        painter.setBrush(QColor(200, 200, 200, 15))
        
        # Border style
        line_style = Qt.DashLine if getattr(model, '_border_style', 'solid') == 'dashed' else Qt.SolidLine
        
        pen = QPen(QColor("#a0a0a0")) # Lighter border
        pen.setWidth(2)
        pen.setStyle(line_style)
        
        if node.graphics_object.isSelected():
            pen.setColor(QColor("#f39c12")) # Highlight when selected
            pen.setWidth(3)

        
        painter.setPen(pen)
        painter.drawRoundedRect(rect, 10.0, 10.0)
        
        # Caption
        painter.setPen(QColor("#dddddd"))
        font = painter.font()
        font.setBold(True)
        painter.setFont(font)
        painter.drawText(QRectF(10, 5, width - 20, 20), Qt.AlignLeft | Qt.AlignVCenter, getattr(model, '_name', 'Frame'))
        
        NodePainter.draw_resize_rect(painter, geom, model)
        return

    if model.name == "DiamondNode":
        width, height = geom.size.width(), geom.size.height()
        
        # Diamond Polygon
        poly = QPolygonF([
            QPointF(width/2, 0),      # Top
            QPointF(width, height/2), # Right
            QPointF(width/2, height), # Bottom
            QPointF(0, height/2)      # Left
        ])
        
        painter.setBrush(QColor(45, 45, 45))
        pen = QPen(QColor("#dddddd"))
        pen.setWidth(2)
        if node.graphics_object.isSelected():
            pen.setColor(QColor("#f39c12"))
            pen.setWidth(3)
        painter.setPen(pen)
        painter.drawPolygon(poly)
        
        # Caption
        painter.setPen(QColor("#dddddd"))
        font = painter.font()
        font.setBold(True)
        painter.setFont(font)
        painter.drawText(QRectF(10, 10, width - 20, height - 20), Qt.AlignCenter, getattr(model, '_name', 'Decision'))
        
        # Draw connection points
        NodePainter.draw_connection_points(painter, geom, node.state, model, scene, node_style, connection_style)
        NodePainter.draw_filled_connection_points(painter, geom, node.state, model, node_style, connection_style)
        return

    if model.name == "CircleNode":
        width, height = geom.size.width(), geom.size.height()
        rect = QRectF(0, 0, width, height)
        
        painter.setBrush(QColor(45, 45, 45))
        pen = QPen(QColor("#dddddd"))
        pen.setWidth(2)
        if node.graphics_object.isSelected():
            pen.setColor(QColor("#f39c12"))
            pen.setWidth(3)
        painter.setPen(pen)
        painter.drawEllipse(rect)
        
        # Caption
        painter.setPen(QColor("#dddddd"))
        painter.drawText(rect, Qt.AlignCenter, getattr(model, '_name', 'Start'))
        
        # Draw connection points
        NodePainter.draw_connection_points(painter, geom, node.state, model, scene, node_style, connection_style)
        NodePainter.draw_filled_connection_points(painter, geom, node.state, model, node_style, connection_style)
        return

    if model.name == "MindMapNode":
        from qtpy.QtGui import QTextOption, QPainterPath
        width, height = geom.size.width(), geom.size.height()
        rect = QRectF(0, 0, width, height)
        level = int(getattr(model, "_level", 1))
        branch_hex = getattr(model, "_color", MINDMAP_ROOT_COLOR if level == 0 else "#10b981") or MINDMAP_ROOT_COLOR
        branch_color = QColor(branch_hex)

        views = scene.views() if scene is not None else []
        is_dark = is_widget_dark(views[0]) if views else is_widget_dark(None)

        is_selected = node.graphics_object.isSelected()
        radius = 14.0 if level == 0 else (10.0 if level == 1 else 8.0)

        # Subtle drop shadow
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(0, 0, 0, 55 if is_dark else 20))
        painter.drawRoundedRect(rect.adjusted(0, 2, 0, 2), radius, radius)

        if level == 0:
            bg = branch_color
            border_color = QColor("#fbbf24") if is_selected else branch_color.darker(115)
            border_w = 2.6 if is_selected else 1.5
            text_color = QColor("#ffffff")
        elif level == 1:
            bg = QColor("#262b36") if is_dark else QColor("#ffffff")
            border_color = QColor("#f59e0b") if is_selected else branch_color
            border_w = 2.4 if is_selected else 1.8
            text_color = QColor("#f3f4f6") if is_dark else QColor("#0f172a")
        else:
            bg = QColor("#1f242d") if is_dark else QColor("#f8fafc")
            subtle_border = QColor(branch_color)
            subtle_border.setAlpha(185)
            border_color = QColor("#f59e0b") if is_selected else subtle_border
            border_w = 2.2 if is_selected else 1.4
            text_color = QColor("#e2e8f0") if is_dark else QColor("#1e293b")

        painter.setBrush(bg)
        painter.setPen(QPen(border_color, border_w))
        painter.drawRoundedRect(rect, radius, radius)

        if level >= 1:
            clip_path = QPainterPath()
            clip_path.addRoundedRect(rect, radius, radius)
            painter.save()
            painter.setClipPath(clip_path)
            tint = QColor(branch_color)
            tint.setAlpha(28 if is_dark else 16)
            painter.setPen(Qt.NoPen)
            painter.setBrush(tint)
            painter.drawRect(rect)
            if level == 1:
                painter.setBrush(branch_color)
                painter.drawRect(QRectF(0, 0, 5.0, height))
            painter.restore()

        font = painter.font()
        font.setFamily("Segoe UI")
        font.setPixelSize(14 if level == 0 else (12 if level == 1 else 11))
        font.setBold(level <= 1)
        painter.setFont(font)
        painter.setPen(text_color)

        pad_left = 14 if level == 1 else 10
        text_rect = rect.adjusted(pad_left, 6, -10, -6)
        opt = QTextOption(Qt.AlignCenter)
        opt.setWrapMode(QTextOption.WrapAtWordBoundaryOrAnywhere)
        painter.drawText(text_rect, getattr(model, "_text", "Idea"), opt)

        NodePainter.draw_connection_points(painter, geom, node.state, model, scene, node_style, connection_style)
        NodePainter.draw_filled_connection_points(painter, geom, node.state, model, node_style, connection_style)
        return

    _original_paint(painter, node, scene, node_style, connection_style)

NodePainter.paint = staticmethod(_patched_paint)

# --- Basic Node Models ---

class GroupNodeWidget(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)

class GroupNodeModel(NodeDataModel):
    name = "GroupNode"
    caption = "Group / Frame"
    
    def __init__(self, **kwargs):
        style = kwargs.get('style')
        parent = kwargs.get('parent')
        NodeDataModel.__init__(self, style=style, parent=parent)
        self._border_style = 'solid'
        self._name = "Frame"
        self._widget = GroupNodeWidget()
        self._widget.setStyleSheet("background: transparent;")
        self._widget.setMinimumSize(300, 300)

    def embedded_widget(self):
        return self._widget
    
    def resizable(self):
        return True

    caption_visible = False
    port_caption_visible = False
        
    num_ports = { PortType.input: 0, PortType.output: 0 }
    data_type = { PortType.input: {}, PortType.output: {} }
    
    def save(self) -> dict:
        return {
            'border_style': self._border_style, 
            'name': self._name,
            'w': self._widget.width(),
            'h': self._widget.height()
        }

    def restore(self, state: dict):
        self._border_style = state.get('border_style', 'solid')
        self._name = state.get('name', 'Frame')
        w = state.get('w', 300)
        h = state.get('h', 300)
        self._widget.setMinimumSize(w, h)
        self._widget.resize(w, h)

class DiamondNodeModel(NodeDataModel):
    name = "DiamondNode"
    caption = "Decision (Diamond)"
    
    def __init__(self, **kwargs):
        style = kwargs.get('style')
        parent = kwargs.get('parent')
        NodeDataModel.__init__(self, style=style, parent=parent)
        self._name = "Is it correct?"
        self._widget = QWidget()
        self._widget.setStyleSheet("background: transparent;")
        self._widget.resize(80, 50)
        self._widget.setMinimumSize(40, 30)

    def embedded_widget(self): return self._widget
    def resizable(self): return True
    caption_visible = False
    port_caption_visible = True
    num_ports = { PortType.input: 2, PortType.output: 2 }
    data_type = {
        PortType.input: {0: NodeDataType(id="Any", name=""), 1: NodeDataType(id="Any", name="")},
        PortType.output: {0: NodeDataType(id="Any", name=""), 1: NodeDataType(id="Any", name="")}
    }
    
    def save(self) -> dict:
        return {
            'name': self._name,
            'w': self._widget.width(),
            'h': self._widget.height()
        }
    def restore(self, state: dict):
        self._name = state.get('name', "Is it correct?")
        w = state.get('w', 80)
        h = state.get('h', 50)
        self._widget.resize(w, h)

class CircleNodeModel(NodeDataModel):
    name = "CircleNode"
    caption = "Start / End"
    
    def __init__(self, **kwargs):
        style = kwargs.get('style')
        parent = kwargs.get('parent')
        NodeDataModel.__init__(self, style=style, parent=parent)
        self._name = "Start"
        self._widget = QWidget()
        self._widget.setStyleSheet("background: transparent;")
        self._widget.resize(60, 30)
        self._widget.setMinimumSize(40, 20)

    def embedded_widget(self): return self._widget
    def resizable(self): return True
    caption_visible = False
    port_caption_visible = True
    num_ports = { PortType.input: 1, PortType.output: 1 }
    data_type = {
        PortType.input: {0: NodeDataType(id="Any", name="")},
        PortType.output: {0: NodeDataType(id="Any", name="")}
    }
    
    def save(self) -> dict:
        return {
            'name': self._name,
            'w': self._widget.width(),
            'h': self._widget.height()
        }
    def restore(self, state: dict):
        self._name = state.get('name', "Start")
        w = state.get('w', 60)
        h = state.get('h', 30)
        self._widget.resize(w, h)

class TextNodeModel(NodeDataModel):
    name = "TextNode"
    caption = "Text Block"
    
    def __init__(self, **kwargs):
        style = kwargs.get('style')
        parent = kwargs.get('parent')
        NodeDataModel.__init__(self, style=style, parent=parent)
        self._text = "Text node"
        self._widget = QLineEdit(self._text)
        self._widget.textChanged.connect(self.on_text_changed)
        self._port_config = {PortType.input: {}, PortType.output: {}}

    def on_text_changed(self, text):
        self._text = text
        
    def embedded_widget(self):
        return self._widget
    
    caption_visible = True
    port_caption_visible = True
        
    num_ports = {
        PortType.input: 1,
        PortType.output: 1,
    }
    
    data_type = {
        PortType.input: {0: NodeDataType(id="Any", name="In")},
        PortType.output: {0: NodeDataType(id="Any", name="Out")},
    }
        
    def save(self) -> dict:
        doc = {
            'text': self._text
        }
        # Serialize _port_config
        serializable_config = {}
        for pt, configs in self._port_config.items():
            serializable_config[str(pt)] = configs
        doc['port_config'] = serializable_config
        return doc

    def restore(self, state: dict):
        self._text = state.get('text', "")
        self._widget.setText(self._text)
        
        config = state.get('port_config', {})
        self._port_config = {PortType.input: {}, PortType.output: {}}
        for pt_str, configs in config.items():
            pt = PortType.input if "input" in pt_str else PortType.output
            # Ensure indexes are integers
            self._port_config[pt] = {int(k): v for k, v in configs.items()}

    port_in_connection_policy = ConnectionPolicy.many
    port_out_connection_policy = ConnectionPolicy.many


class DatabaseNodeModel(NodeDataModel):
    name = "DatabaseNode"
    caption = "Database"
    
    def __init__(self, **kwargs):
        style = kwargs.get('style')
        parent = kwargs.get('parent')
        NodeDataModel.__init__(self, style=style, parent=parent)
        self._table_name = "Database"
        self._widget = QLineEdit(self._table_name)
        self._widget.setStyleSheet("background: #333; color: #fff; border: 1px solid #555; padding: 2px;")
        self._widget.textChanged.connect(self.on_text_changed)
        self._port_config = {PortType.input: {}, PortType.output: {}}

    def on_text_changed(self, text):
        self._table_name = text

    def embedded_widget(self):
        return self._widget

    caption_visible = True
    port_caption_visible = True
        
    num_ports = {
        PortType.input: 2,
        PortType.output: 2,
    }
    
    data_type = {
        PortType.input: {
            0: NodeDataType(id="Any", name="In 0"),
            1: NodeDataType(id="Any", name="In 1")
        },
        PortType.output: {
            0: NodeDataType(id="Any", name="Out 0"),
            1: NodeDataType(id="Any", name="Out 1")
        },
    }

    def save(self) -> dict:
        doc = {
            'table_name': self._table_name
        }
        serializable_config = {}
        for pt, configs in self._port_config.items():
            serializable_config[str(pt)] = configs
        doc['port_config'] = serializable_config
        return doc

    def restore(self, state: dict):
        self._table_name = state.get('table_name', "Database")
        self._widget.setText(self._table_name)
        
        config = state.get('port_config', {})
        self._port_config = {PortType.input: {}, PortType.output: {}}
        for pt_str, configs in config.items():
            pt = PortType.input if "input" in pt_str else PortType.output
            self._port_config[pt] = {int(k): v for k, v in configs.items()}

    port_in_connection_policy = ConnectionPolicy.many
    port_out_connection_policy = ConnectionPolicy.many


class DatabaseTableWidget(QWidget):
    def __init__(self, table_name="Table", columns=None, parent=None):
        super().__init__(parent)
        self.layout = QVBoxLayout(self)
        self.layout.setContentsMargins(5, 5, 5, 5)
        self.layout.setSpacing(2)

        # Table Name
        self.name_edit = QLineEdit(table_name)
        self.name_edit.setStyleSheet("font-weight: bold; background: #333; color: white;")
        self.layout.addWidget(self.name_edit)

        # Columns Label
        self.layout.addWidget(QLabel("Columns:"))
        
        # Columns Container
        self.cols_container = QWidget()
        self.cols_layout = QVBoxLayout(self.cols_container)
        self.cols_layout.setContentsMargins(0, 0, 0, 0)
        self.cols_layout.setSpacing(2)
        self.layout.addWidget(self.cols_container)

        self.columns_edits = []
        if columns:
            for col in columns:
                self.add_column_edit(col)
        else:
            self.add_column_edit("id")

        # Add Column Button
        self.add_btn = QPushButton("+ Column")
        self.add_btn.setStyleSheet("background: #444; color: #ddd; font-size: 10px;")
        self.add_btn.clicked.connect(lambda: self.add_column_edit(""))
        self.layout.addWidget(self.add_btn)

    def add_column_edit(self, text):
        edit = QLineEdit(text)
        edit.setPlaceholderText("column_name")
        edit.setStyleSheet("background: #222; color: #bbb; border: 1px solid #444;")
        self.cols_layout.addWidget(edit)
        self.columns_edits.append(edit)
        # Inform the node that the size might have changed
        self.parent().model.embedded_widget_size_updated.emit() if self.parent() and hasattr(self.parent(), 'model') else None

    def get_columns(self):
        return [e.text() for e in self.columns_edits if e.text().strip()]

    def get_table_name(self):
        return self.name_edit.text()


class DatabaseTableNodeModel(NodeDataModel):
    name = "DatabaseTableNode"
    caption = "DB Table"
    
    def __init__(self, **kwargs):
        style = kwargs.get('style')
        parent = kwargs.get('parent')
        NodeDataModel.__init__(self, style=style, parent=parent)
        self._columns = ["id", "name", "created_at"]
        self._table_name = "NewTable"
        self._widget = DatabaseTableWidget(self._table_name, self._columns)
        self._widget.model = self
        self._port_config = {PortType.input: {}, PortType.output: {}}

    def embedded_widget(self):
        return self._widget

    def resizable(self):
        return True

    caption_visible = True
    port_caption_visible = True
        
    num_ports = {
        PortType.input: 1,
        PortType.output: 1,
    }
    
    data_type = {
        PortType.input: {0: NodeDataType(id="Any", name="In")},
        PortType.output: {0: NodeDataType(id="Any", name="Out")},
    }

    def save(self) -> dict:
        doc = {
            'table_name': self._widget.get_table_name(),
            'columns': self._widget.get_columns()
        }
        serializable_config = {}
        for pt, configs in self._port_config.items():
            serializable_config[str(pt)] = configs
        doc['port_config'] = serializable_config
        return doc

    def restore(self, state: dict):
        self._table_name = state.get('table_name', "NewTable")
        self._columns = state.get('columns', ["id"])
        self._widget = DatabaseTableWidget(self._table_name, self._columns)
        self._widget.model = self
        
        config = state.get('port_config', {})
        self._port_config = {PortType.input: {}, PortType.output: {}}
        for pt_str, configs in config.items():
            pt = PortType.input if "input" in pt_str else PortType.output
            self._port_config[pt] = {int(k): v for k, v in configs.items()}

    port_in_connection_policy = ConnectionPolicy.many
    port_out_connection_policy = ConnectionPolicy.many


class ArchitectureNodeWidget(QWidget):
    _icon_map = None
    _icon_names = None

    @classmethod
    def load_icons(cls):
        if cls._icon_map is not None:
            return
        cls._icon_map = {
            "bucket": "s3.png",
            "api": "api_gateway.png",
            "gateway": "api_gateway.png",
            "pc": "client.png",
            "computer": "client.png"
        }
        cls._icon_names = ["Bucket", "API Gateway", "Gateway", "PC", "Computer"]
        
        icons_dir = os.path.join("resources", "icons")
        if os.path.exists(icons_dir):
            for file in os.listdir(icons_dir):
                if file.endswith(".png"):
                    base_name = file[:-4]
                    formatted_name = base_name.replace("_", " ").title()
                    # Priority to exact file names
                    if base_name.lower() not in cls._icon_map:
                        cls._icon_map[base_name.lower()] = file
                    if formatted_name not in cls._icon_names:
                        cls._icon_names.append(formatted_name)

    def __init__(self, name="Client", parent=None):
        super().__init__(parent)
        self.load_icons()
        self.layout = QVBoxLayout(self)
        self.layout.setContentsMargins(0, 0, 0, 0)
        self.layout.setSpacing(2)
        
        self.image_label = QLabel()
        self.image_label.setAlignment(Qt.AlignCenter)
        self.image_label.setMinimumSize(40, 40)
        self.image_label.setStyleSheet("background: transparent;")
        
        self.name_edit = QLineEdit(name)
        self.name_edit.setAlignment(Qt.AlignCenter)
        self.name_edit.setStyleSheet("background: rgba(0,0,0,80); color: white; border: none; font-weight: bold; font-size: 11px;")
        self.name_edit.textChanged.connect(self.update_icon)
        
        self.completer = QCompleter(self._icon_names, self)
        self.completer.setCaseSensitivity(Qt.CaseInsensitive)
        self.name_edit.setCompleter(self.completer)
        
        self.layout.addWidget(self.image_label)
        self.layout.addWidget(self.name_edit)
        
        # Set a fixed, compact size for the icon node
        self.setFixedSize(100, 80)
        
        self.update_icon(name)

    def update_icon(self, name):
        name_lower = name.lower()
        
        icon_file = "client.png" # Default
        for key, file in self._icon_map.items():
            if key in name_lower:
                icon_file = file
                break
        
        icon_path = os.path.join("resources", "icons", icon_file)
        if os.path.exists(icon_path):
            pixmap = QPixmap(icon_path)
            # Use a slightly smaller target for the scaling to fit nicely in the fixed size
            self.image_label.setPixmap(pixmap.scaled(60, 60, Qt.KeepAspectRatio, Qt.SmoothTransformation))
        else:
            self.image_label.setText("?")

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.update_icon(self.name_edit.text())


class ArchitectureNodeModel(NodeDataModel):
    name = "ArchitectureNode"
    caption = "Arch Component"
    
    def __init__(self, **kwargs):
        style = kwargs.get('style')
        parent = kwargs.get('parent')
        NodeDataModel.__init__(self, style=style, parent=parent)
        self._name = "Client"
        self._widget = ArchitectureNodeWidget(self._name)
        self._widget.model = self
        self._port_config = {PortType.input: {}, PortType.output: {}}

    def embedded_widget(self):
        return self._widget

    def resizable(self):
        return False

    caption_visible = False
    port_caption_visible = True
        
    num_ports = {
        PortType.input: 1,
        PortType.output: 1,
    }
    
    data_type = {
        PortType.input: {0: NodeDataType(id="Any", name="In")},
        PortType.output: {0: NodeDataType(id="Any", name="Out")},
    }

    def save(self) -> dict:
        doc = {
            'name': self._widget.name_edit.text()
        }
        serializable_config = {}
        for pt, configs in self._port_config.items():
            serializable_config[str(pt)] = configs
        doc['port_config'] = serializable_config
        return doc

    def restore(self, state: dict):
        self._name = state.get('name', "Client")
        self._widget.name_edit.setText(self._name)
        
        config = state.get('port_config', {})
        self._port_config = {PortType.input: {}, PortType.output: {}}
        for pt_str, configs in config.items():
            pt = PortType.input if "input" in pt_str else PortType.output
            self._port_config[pt] = {int(k): v for k, v in configs.items()}

    port_in_connection_policy = ConnectionPolicy.many
    port_out_connection_policy = ConnectionPolicy.many


class MindMapNodeModel(NodeDataModel):
    name = "MindMapNode"
    caption = "Idea / Branch"
    caption_visible = False
    port_caption_visible = False

    num_ports = {
        PortType.input: 2,
        PortType.output: 2,
    }

    data_type = {
        PortType.input: {0: NodeDataType(id="Any", name=""), 1: NodeDataType(id="Any", name="")},
        PortType.output: {0: NodeDataType(id="Any", name=""), 1: NodeDataType(id="Any", name="")},
    }

    port_in_connection_policy = ConnectionPolicy.many
    port_out_connection_policy = ConnectionPolicy.many

    def __init__(self, **kwargs):
        style = kwargs.get('style')
        parent = kwargs.get('parent')
        NodeDataModel.__init__(self, style=style, parent=parent)
        self._text = "Idea"
        self._level = 1
        self._color = MINDMAP_BRANCH_COLORS[0]
        self._widget = QWidget()
        self._widget.setStyleSheet("background: transparent;")
        w, h = compute_mindmap_node_size(self._text, self._level)
        self._widget.resize(w, h)
        self._widget.setMinimumSize(110, 36)
        self._port_config = {PortType.input: {}, PortType.output: {}}

    def embedded_widget(self):
        return self._widget

    def resizable(self):
        return True

    def save(self) -> dict:
        serializable_config = {}
        for pt, configs in self._port_config.items():
            serializable_config[str(pt)] = configs
        return {
            'text': self._text,
            'level': self._level,
            'color': self._color,
            'w': self._widget.width(),
            'h': self._widget.height(),
            'port_config': serializable_config,
        }

    def restore(self, state: dict):
        self._text = state.get('text', "Idea")
        self._level = int(state.get('level', 1))
        default_color = MINDMAP_ROOT_COLOR if self._level == 0 else MINDMAP_BRANCH_COLORS[0]
        self._color = state.get('color', default_color) or default_color
        default_w, default_h = compute_mindmap_node_size(self._text, self._level)
        w = int(state.get('w', default_w))
        h = int(state.get('h', default_h))
        self._widget.resize(w, h)

        config = state.get('port_config', {})
        self._port_config = {PortType.input: {}, PortType.output: {}}
        for pt_str, configs in config.items():
            pt = PortType.input if "input" in pt_str else PortType.output
            self._port_config[pt] = {int(k): v for k, v in configs.items()}


# --- Main Tab Widget ---

class NewDiagramDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle(tr("new_diagram_title", "New Diagram"))
        self.setFixedWidth(300)
        layout = QVBoxLayout(self)

        layout.addWidget(QLabel(tr("diagram_name_label", "Diagram Name:")))
        self.name_input = QLineEdit()
        self.name_input.setPlaceholderText(tr("diagram_name_placeholder", "Enter diagram name..."))
        layout.addWidget(self.name_input)

        layout.addWidget(QLabel(tr("diagram_type_label", "Diagram Type:")))
        self.type_combo = QComboBox()
        self.type_combo.addItem(tr("diagram_type_arch", "Advanced Architecture"), "Advanced Architecture")
        self.type_combo.addItem(tr("diagram_type_flow", "Basic Flowchart"), "Basic Flowchart")
        self.type_combo.addItem(tr("diagram_type_mindmap", "Mind Map"), "Mind Map")
        layout.addWidget(self.type_combo)

        self.buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel, Qt.Horizontal, self)
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        layout.addWidget(self.buttons)

    def get_data(self):
        return self.name_input.text(), (self.type_combo.currentData() or self.type_combo.currentText())


class ProjectDiagramTab(QWidget):
    def __init__(self, main_window):
        super().__init__()
        self.main_window = main_window
        self.setObjectName("ProjectDiagramTab")
        self.current_diagram_file = None
        self.current_project_name = ""
        self.project_id = None
        self.diagrams_dir = ""
        self._diagrams_to_delete = []
        self._confirm_mode = None
        self._confirm_name_text = ""
        self._confirm_count = 0

        if not HAS_NODE_EDITOR:
            layout = QVBoxLayout(self)
            self.project_header_label = QLabel()
            self.project_header_label.setFixedHeight(26)
            self.project_header_label.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
            self.project_header_label.setStyleSheet("margin: 0px; padding: 0px;")
            layout.addWidget(self.project_header_label)
            layout.addWidget(QLabel("Error: qtpynodeeditor is not installed. Please run `poetry add qtpynodeeditor`"))
            return

        self.main_layout = QVBoxLayout(self)
        self.main_layout.setContentsMargins(15, 15, 15, 15)
        self.main_layout.setSpacing(8)

        # Project contextual header
        self.project_header_label = QLabel()
        self.project_header_label.setFixedHeight(26)
        self.project_header_label.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        self.project_header_label.setStyleSheet("margin: 0px; padding: 0px;")
        self.main_layout.addWidget(self.project_header_label)

        # Confirmation Widget (Inline - Top Level)
        self.confirmation_widget = QWidget()
        self.confirmation_widget.setVisible(False)
        self.confirm_layout = QHBoxLayout(self.confirmation_widget)
        self.confirm_layout.setContentsMargins(0, 5, 0, 5)
        self.confirm_layout.setSpacing(8)

        self.confirm_label = QLabel("")
        self.confirm_label.setStyleSheet("color: #e74c3c; font-weight: bold;")
        self.confirm_layout.addWidget(self.confirm_label)

        self.confirm_yes_btn = QPushButton(tr("btn_yes_delete"))
        self.confirm_yes_btn.setCursor(Qt.PointingHandCursor)
        self.confirm_yes_btn.setStyleSheet(
            "background-color: #e74c3c; color: white; padding: 5px 12px; border: none; border-radius: 4px; font-weight: bold;"
        )
        self.confirm_yes_btn.clicked.connect(self.perform_delete)
        self.confirm_layout.addWidget(self.confirm_yes_btn)

        self.confirm_no_btn = QPushButton(tr("btn_cancel"))
        self.confirm_no_btn.setCursor(Qt.PointingHandCursor)
        self.confirm_no_btn.setStyleSheet("padding: 5px 12px;")
        self.confirm_no_btn.clicked.connect(self.cancel_delete)
        self.confirm_layout.addWidget(self.confirm_no_btn)

        self.confirm_layout.addStretch()

        self.main_layout.addWidget(self.confirmation_widget)

        # Selection Bar (Multi-select)
        self.selection_bar = QWidget()
        self.selection_bar.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.selection_bar.setVisible(False)
        selection_layout = QHBoxLayout(self.selection_bar)
        selection_layout.setContentsMargins(0, 2, 0, 2)
        selection_layout.setSpacing(8)

        self.select_all_checkbox = VisibleCheckBox(tr("select_all"))
        self.select_all_checkbox.setCursor(Qt.PointingHandCursor)
        self.select_all_checkbox.clicked.connect(self._on_select_all_clicked)
        selection_layout.addWidget(self.select_all_checkbox)

        selection_layout.addStretch()

        self.delete_selected_btn = QPushButton(tr("delete_selected"))
        self.delete_selected_btn.setIcon(get_fa_icon("trash", color="#e74c3c", size=13))
        self.delete_selected_btn.setIconSize(QSize(13, 13))
        self.delete_selected_btn.setCursor(Qt.PointingHandCursor)
        self.delete_selected_btn.setStyleSheet("""
            QPushButton {
                padding: 4px 10px;
                border-radius: 4px;
                border: 1px solid #e74c3c;
                color: #e74c3c;
                background: transparent;
                font-weight: 600;
            }
            QPushButton:hover {
                background-color: rgba(231, 76, 60, 0.14);
            }
        """)
        self.delete_selected_btn.clicked.connect(self.on_delete_selected_clicked)
        selection_layout.addWidget(self.delete_selected_btn)

        self.main_layout.addWidget(self.selection_bar)

        # Explorer section (Left)
        self.explorer_group = QWidget()
        self.explorer_layout = QVBoxLayout(self.explorer_group)
        self.explorer_layout.setContentsMargins(0, 0, 0, 0)
        
        self.diagrams_list = QListWidget()
        self.diagrams_list.itemClicked.connect(self.open_selected_diagram)
        self.diagrams_list.itemDoubleClicked.connect(self._prompt_rename_diagram)
        self.diagrams_list.installEventFilter(self)
        self.explorer_layout.addWidget(self.diagrams_list)
        
        # Editor section (Right)
        self.editor_group = QWidget()
        self.editor_layout = QVBoxLayout(self.editor_group)
        
        self.toolbar = QHBoxLayout()
        self.toolbar.setSpacing(6)
        self.new_btn = QPushButton(tr("new_diagram", "New"))
        self.new_btn.setIcon(get_fa_icon("plus", color="#9cdcfe", size=14))
        self.new_btn.setIconSize(QSize(14, 14))
        self.new_btn.setFixedHeight(32)
        self.new_btn.setCursor(Qt.PointingHandCursor)
        self.new_btn.setFocusPolicy(Qt.NoFocus)
        self.new_btn.clicked.connect(self.create_new_diagram)

        self.center_btn = QPushButton()
        self.center_btn.clicked.connect(self.center_view)

        self.smart_route_btn = QPushButton()
        self.smart_route_btn.clicked.connect(self.smart_route_connections)

        self.auto_layout_btn = QPushButton()
        self.auto_layout_btn.clicked.connect(self.auto_arrange_nodes)

        self.route_style_btn = QPushButton()
        self.route_style_btn.clicked.connect(self.toggle_route_style)

        self.export_img_btn = QPushButton()
        self.export_img_btn.clicked.connect(self.export_diagram_as_image)

        self.clear_btn = QPushButton()
        self.clear_btn.clicked.connect(self.clear_scene)
        
        self.toolbar.addWidget(self.new_btn)
        self.toolbar.addWidget(self.center_btn)
        self.toolbar.addWidget(self.smart_route_btn)
        self.toolbar.addWidget(self.auto_layout_btn)
        self.toolbar.addWidget(self.route_style_btn)
        self.toolbar.addWidget(self.export_img_btn)
        self.toolbar.addWidget(self.clear_btn)
        self.toolbar.addStretch()
        self.editor_layout.addLayout(self.toolbar)

        # Initialize Node Editor
        self._current_diagram_type = "Advanced Architecture"
        self.registry = self.register_models()
        self.scene = FlowScene(registry=self.registry)
        self._attach_scene_hooks(self.scene)
        self._refresh_toolbar_styles()
        self.view = FlowView(self.scene)
        self.view.viewport().installEventFilter(self)
        self.editor_layout.addWidget(self.view)

        # Splitter
        self.splitter = QSplitter(Qt.Horizontal)
        self.splitter.addWidget(self.explorer_group)
        self.splitter.addWidget(self.editor_group)
        self.splitter.setSizes([150, 650])
        self.main_layout.addWidget(self.splitter, 1)
        
        self.setEnabled(False)

    def register_models(self):
        registry = DataModelRegistry()
        registry.register_model(GroupNodeModel, "Groups")
        registry.register_model(DiamondNodeModel, "Flowchart")
        registry.register_model(CircleNodeModel, "Flowchart")
        registry.register_model(TextNodeModel, "Shapes")
        registry.register_model(DatabaseNodeModel, "Architecture")
        registry.register_model(DatabaseTableNodeModel, "Database")
        registry.register_model(ArchitectureNodeModel, "Architecture")
        registry.register_model(MindMapNodeModel, "Mind Map")
        return registry

    def register_basic_models(self):
        registry = DataModelRegistry()
        registry.register_model(GroupNodeModel, "Groups")
        registry.register_model(DiamondNodeModel, "Flowchart")
        registry.register_model(CircleNodeModel, "Flowchart")
        registry.register_model(TextNodeModel, "Flowchart")
        return registry

    def register_mindmap_models(self):
        registry = DataModelRegistry()
        registry.register_model(MindMapNodeModel, "Mind Map")
        registry.register_model(GroupNodeModel, "Groups")
        return registry

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Delete and self.diagrams_list.hasFocus():
            checked_items = self._get_checked_items(visible_only=True)
            if checked_items:
                self._prompt_delete_items(checked_items)
                return
            current = self.diagrams_list.currentItem()
            if current is not None:
                self._prompt_delete_items([current])
                return
        super().keyPressEvent(event)

    def update_project_name(self, name):
        """Actualiza el encabezado contextual con el nombre del proyecto."""
        self.current_project_name = name or ""
        if hasattr(self, "project_header_label"):
            self.project_header_label.setText(format_project_header(self.current_project_name))

    def retranslate_ui(self):
        if getattr(self, "current_project_name", ""):
            self.project_header_label.setText(format_project_header(self.current_project_name))
        if not hasattr(self, "new_btn"):
            return
        self.new_btn.setText(tr("new_diagram", "New"))
        self._refresh_toolbar_styles()
        self.select_all_checkbox.setText(tr("select_all"))
        self._update_selection_controls()
        if self.confirmation_widget.isVisible():
            self._update_confirm_label()
        self.confirm_yes_btn.setText(tr("btn_yes_delete"))
        self.confirm_no_btn.setText(tr("btn_cancel"))

    def _attach_diagram_item_widget(self, item, filename, checked=False):
        full_path = item.data(Qt.UserRole) or (
            os.path.join(self.diagrams_dir, filename) if self.diagrams_dir else filename
        )
        item.setText("")
        item.setData(Qt.UserRole, full_path)
        item.setData(Qt.UserRole + 1, filename)
        item.setData(Qt.UserRole + 2, bool(checked))

        row_widget = QWidget()
        row_widget.setStyleSheet("background: transparent;")
        row_layout = QHBoxLayout(row_widget)
        row_layout.setContentsMargins(6, 4, 6, 4)
        row_layout.setSpacing(8)

        checkbox = VisibleCheckBox()
        checkbox.setCursor(Qt.PointingHandCursor)
        checkbox.setChecked(bool(checked))
        checkbox.toggled.connect(
            lambda is_checked, target_item=item: self._on_diagram_checkbox_toggled(target_item, is_checked)
        )
        row_layout.addWidget(checkbox)

        icon_label = QLabel()
        icon_label.setStyleSheet("background: transparent;")
        icon_label.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        icon_label.setPixmap(get_fa_icon("diagram-project", color="#9cdcfe", size=14).pixmap(QSize(14, 14)))
        row_layout.addWidget(icon_label)

        name_label = QLabel(filename)
        name_label.setObjectName("diagram_name_label")
        name_label.setStyleSheet("background: transparent;")
        name_label.setMinimumWidth(0)
        name_label.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        row_layout.addWidget(name_label, stretch=1)

        row_widget.name_label = name_label
        item.setSizeHint(QSize(0, max(30, row_widget.sizeHint().height())))
        self.diagrams_list.setItemWidget(item, row_widget)

    def _get_item_checkbox(self, item):
        widget = self.diagrams_list.itemWidget(item)
        if widget is None:
            return None
        return widget.findChild(VisibleCheckBox)

    def _get_item_filename(self, item):
        return item.data(Qt.UserRole + 1) or os.path.basename(item.data(Qt.UserRole) or "")

    def _get_checked_items(self, visible_only=True):
        checked = []
        for i in range(self.diagrams_list.count()):
            item = self.diagrams_list.item(i)
            if visible_only and item.isHidden():
                continue
            cb = self._get_item_checkbox(item)
            if cb is not None and cb.isChecked():
                checked.append(item)
        return checked

    def _update_selection_controls(self):
        visible_count = 0
        checked_count = 0
        for i in range(self.diagrams_list.count()):
            item = self.diagrams_list.item(i)
            if item.isHidden():
                continue
            visible_count += 1
            cb = self._get_item_checkbox(item)
            if cb is not None and cb.isChecked():
                checked_count += 1

        has_selection = checked_count > 0
        self.selection_bar.setVisible(has_selection)

        self.select_all_checkbox.blockSignals(True)
        self.select_all_checkbox.setEnabled(has_selection)
        self.select_all_checkbox.setChecked(visible_count > 0 and checked_count == visible_count)
        self.select_all_checkbox.blockSignals(False)

        self.delete_selected_btn.setEnabled(has_selection)
        self.delete_selected_btn.setIcon(get_fa_icon("trash", color="#e74c3c", size=13))
        self.delete_selected_btn.setText(
            tr("delete_selected_count").format(count=checked_count)
            if has_selection
            else tr("delete_selected")
        )

    def _on_diagram_checkbox_toggled(self, item, checked):
        item.setData(Qt.UserRole + 2, bool(checked))
        if self.confirmation_widget.isVisible():
            self.cancel_delete()
        self._update_selection_controls()

    def _on_select_all_clicked(self, checked):
        for i in range(self.diagrams_list.count()):
            item = self.diagrams_list.item(i)
            if item.isHidden():
                continue
            cb = self._get_item_checkbox(item)
            if cb is not None:
                cb.blockSignals(True)
                cb.setChecked(checked)
                cb.blockSignals(False)
            item.setData(Qt.UserRole + 2, bool(checked))
        if self.confirmation_widget.isVisible():
            self.cancel_delete()
        self._update_selection_controls()

    def _update_confirm_label(self):
        if self._confirm_mode == "single":
            self.confirm_label.setText(
                tr("confirm_delete_record").format(key=self._confirm_name_text)
            )
        elif self._confirm_mode == "bulk":
            self.confirm_label.setText(
                tr("confirm_delete_selected_diagrams").format(count=self._confirm_count)
            )

    def _prompt_delete_items(self, items):
        paths = [item.data(Qt.UserRole) for item in items if item and item.data(Qt.UserRole)]
        if not paths:
            return
        self._diagrams_to_delete = paths
        if len(items) == 1:
            self._confirm_mode = "single"
            self._confirm_name_text = self._get_item_filename(items[0])
            self._confirm_count = 1
        else:
            self._confirm_mode = "bulk"
            self._confirm_name_text = ""
            self._confirm_count = len(paths)
        self._update_confirm_label()
        self.confirmation_widget.setVisible(True)

    def on_delete_selected_clicked(self):
        checked_items = self._get_checked_items(visible_only=True)
        if not checked_items:
            return
        self._prompt_delete_items(checked_items)

    def set_project_id(self, project_id):
        self.project_id = str(project_id) if project_id else None
        self.cancel_delete()
        self.diagrams_list.clear()
        self.clear_scene()
        self.current_diagram_file = None
        self._update_selection_controls()
        
        if project_id:
            self.setEnabled(True)
            self.diagrams_dir = os.path.join(self.main_window.storage_dir, self.project_id, "diagrams")
            if not os.path.exists(self.diagrams_dir):
                try: os.makedirs(self.diagrams_dir)
                except OSError: pass
            self.load_diagrams_from_dir()
        else:
            self.setEnabled(False)

    def load_diagrams_from_dir(self):
        self.cancel_delete()
        self.diagrams_list.clear()
        if os.path.exists(self.diagrams_dir):
            files = [f for f in os.listdir(self.diagrams_dir) if f.endswith('.json')]
            for f in files:
                item = QListWidgetItem()
                item.setData(Qt.UserRole, os.path.join(self.diagrams_dir, f))
                self.diagrams_list.addItem(item)
                self._attach_diagram_item_widget(item, f, False)
        self._update_selection_controls()

    @Slot()
    def create_new_diagram(self):
        if not self.project_id:
            if hasattr(self, 'main_window') and self.main_window.project_list_widget.count() > 0:
                first_item = self.main_window.project_list_widget.item(0)
                self.main_window.project_list_widget.setCurrentItem(first_item)
                self.main_window.display_project_info(first_item)
                self.main_window.tabs.setCurrentWidget(self)
            else:
                QMessageBox.warning(
                    self,
                    tr("warning", "Warning"),
                    tr("diagram_select_project", "Select a project before creating a diagram."),
                )
                return

        dialog = NewDiagramDialog(self)
        if dialog.exec():
            name, diagram_type = dialog.get_data()
            if name:
                if not name.lower().endswith(".json"): name += ".json"
                path = os.path.join(self.diagrams_dir, name)
                try:
                    # Create empty scene json
                    empty_scene = {"type": diagram_type, "nodes": [], "connections": []}
                            
                    with open(path, 'w', encoding='utf-8') as f:
                        f.write(json.dumps(empty_scene, indent=4))
                    
                    self.load_diagrams_from_dir()
                    for i in range(self.diagrams_list.count()):
                        item = self.diagrams_list.item(i)
                        if item.data(Qt.UserRole) == path:
                            self.diagrams_list.setCurrentItem(item)
                            self.open_selected_diagram(item)
                            break
                except Exception as e:
                    QMessageBox.critical(self, "Error", str(e))

    @Slot()
    def open_selected_diagram(self, item):
        self.current_diagram_file = item.data(Qt.UserRole)
        if os.path.exists(self.current_diagram_file):
            try:
                with open(self.current_diagram_file, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                
                diagram_type = data.get("type", "Advanced Architecture")
                self._current_diagram_type = diagram_type

                # Load models based on diagram type
                if diagram_type == "Basic Flowchart":
                    self.registry = self.register_basic_models()
                elif diagram_type == "Mind Map":
                    self.registry = self.register_mindmap_models()
                else:
                    self.registry = self.register_models()
                
                # We update the scene to reflect only the allowed node models
                old_scene = self.scene
                self.scene = FlowScene(registry=self.registry)
                self._attach_scene_hooks(self.scene, connect_autosave=True)
                
                self.view.setScene(self.scene)
                
                self.scene.__setstate__(data)
                self._update_route_style_btn()
                for n in self.scene.nodes.values():
                    if n.model.name == "GroupNode":
                        n.graphics_object.setZValue(-10)

                if self.scene.nodes:
                    QTimer.singleShot(0, self.center_view)

                self.center_btn.setVisible(True)
                self.clear_btn.setVisible(True)

            except Exception as e:
                import traceback; traceback.print_exc()
                QMessageBox.critical(
                    self,
                    tr("error", "Error"),
                    tr("diagram_load_error", "Could not load diagram: {error}").format(error=e),
                )

    @Slot()
    def save_current_diagram(self):
        if self.current_diagram_file:
            try:
                data = self.scene.__getstate__()
                data["type"] = getattr(self, "_current_diagram_type", "Advanced Architecture")
                with open(self.current_diagram_file, 'w', encoding='utf-8') as f:
                    json.dump(data, f, indent=4)
            except Exception as e:
                QMessageBox.critical(
                    self,
                    tr("error", "Error"),
                    tr("diagram_save_error", "Could not save diagram: {error}").format(error=e),
                )

    @Slot()
    def clear_scene(self):
        self.scene.clear_scene()

    def _attach_scene_hooks(self, scene, connect_autosave: bool = False):
        if not hasattr(scene, "_route_mode"):
            scene._route_mode = "bezier"
        scene._route_save_callback = self.save_current_diagram
        scene.node_context_menu.connect(self.show_node_context_menu)
        scene.node_created.connect(self.on_node_created)
        if connect_autosave:
            scene.node_deleted.connect(self.save_current_diagram)
            scene.connection_created.connect(self.save_current_diagram)
            scene.connection_deleted.connect(self.save_current_diagram)
            scene.node_moved.connect(self.save_current_diagram)

    def _style_toolbar_icon_btn(
        self, btn: QPushButton, icon_name: str, tooltip: str, *, active: bool = False
    ):
        """Configura un botón cuadrado solo-icono de 32x32 con hover adaptativo al tema."""
        is_dark = is_widget_dark(self)
        mono = is_monochrome_dark_theme(self)
        tokens = get_theme_tokens(self)
        if active:
            icon_color = tokens["accent"]
            rest_bg = tokens["accent_soft_bg"]
            rest_border = f"1px solid {'rgba(255, 255, 255, 0.40)' if mono else 'rgba(59, 130, 246, 0.45)'}"
        else:
            icon_color = "#d4d4d4" if mono else ("#cbd5e1" if is_dark else "#475569")
            rest_bg = "rgba(128, 128, 128, 0.10)"
            rest_border = "1px solid rgba(128, 128, 128, 0.22)"

        if mono:
            hover_bg = "rgba(255, 255, 255, 0.14)"
            pressed_bg = "rgba(255, 255, 255, 0.22)"
            hover_border = "1px solid rgba(255, 255, 255, 0.45)"
            pressed_border = "1px solid #ffffff"
        else:
            hover_bg = "rgba(59, 130, 246, 0.18)" if is_dark else "rgba(59, 130, 246, 0.12)"
            pressed_bg = "rgba(59, 130, 246, 0.28)" if is_dark else "rgba(59, 130, 246, 0.22)"
            hover_border = "1px solid rgba(59, 130, 246, 0.55)"
            pressed_border = "1px solid #3b82f6"

        btn.setText("")
        btn.setFixedSize(32, 32)
        btn.setIcon(get_fa_icon(icon_name, color=icon_color, size=15))
        btn.setIconSize(QSize(15, 15))
        btn.setCursor(Qt.PointingHandCursor)
        btn.setFocusPolicy(Qt.NoFocus)
        btn.setToolTip(tooltip)
        btn.setStyleSheet(
            f"""
            QPushButton {{
                background-color: {rest_bg};
                border: {rest_border};
                border-radius: 6px;
                padding: 0px;
                margin: 0px;
                min-width: 30px;
                max-width: 30px;
                min-height: 30px;
                max-height: 30px;
            }}
            QPushButton:hover {{
                background-color: {hover_bg};
                border: {hover_border};
            }}
            QPushButton:pressed {{
                background-color: {pressed_bg};
                border: {pressed_border};
                padding: 0px;
            }}
            """
        )

    def _refresh_toolbar_styles(self):
        if not hasattr(self, "new_btn"):
            return
        is_dark = is_widget_dark(self)
        mono = is_monochrome_dark_theme(self)
        new_hover = "rgba(128, 128, 128, 0.24)" if is_dark else "rgba(15, 23, 42, 0.10)"
        new_pressed = "rgba(128, 128, 128, 0.34)" if is_dark else "rgba(15, 23, 42, 0.16)"
        hover_border = "rgba(255, 255, 255, 0.45)" if mono else "rgba(59, 130, 246, 0.50)"
        self.new_btn.setIcon(get_fa_icon("plus", color="#9cdcfe", size=14))
        self.new_btn.setIconSize(QSize(14, 14))
        self.new_btn.setStyleSheet(
            f"""
            QPushButton {{
                background-color: rgba(128, 128, 128, 0.12);
                border: 1px solid rgba(128, 128, 128, 0.25);
                border-radius: 6px;
                padding: 4px 12px;
                font-size: 12px;
                font-weight: 600;
            }}
            QPushButton:hover {{
                background-color: {new_hover};
                border: 1px solid {hover_border};
            }}
            QPushButton:pressed {{
                background-color: {new_pressed};
                padding: 4px 12px;
            }}
            """
        )
        self._style_toolbar_icon_btn(
            self.center_btn, "crosshairs", tr("center_view", "Center View")
        )
        self._style_toolbar_icon_btn(
            self.smart_route_btn,
            "wand-magic-sparkles",
            tr("smart_route_tooltip", "Intelligently route connections to avoid crossing nodes and overlaps"),
        )
        self._style_toolbar_icon_btn(
            self.auto_layout_btn,
            "sitemap",
            tr("auto_arrange_tooltip", "Automatically arrange nodes and optimize all connections"),
        )
        self._update_route_style_btn()
        self._style_toolbar_icon_btn(
            self.export_img_btn, "file-export", tr("export_image", "Export Image")
        )
        self._style_toolbar_icon_btn(
            self.clear_btn, "broom", tr("clear_scene", "Clear Scene")
        )

    def changeEvent(self, event):
        if event.type() in (QEvent.PaletteChange, QEvent.ApplicationPaletteChange, QEvent.StyleChange):
            if hasattr(self, "new_btn"):
                self._refresh_toolbar_styles()
                QTimer.singleShot(0, self._refresh_toolbar_styles)
        super().changeEvent(event)

    def _update_route_style_btn(self):
        if not hasattr(self, "route_style_btn") or not hasattr(self, "scene"):
            return
        mode = getattr(self.scene, "_route_mode", "bezier")
        base_tip = tr(
            "route_style_tooltip",
            "Switch connector path style between smooth curve and orthogonal",
        )
        if mode == "orthogonal":
            mode_label = tr("route_style_ortho", "Orthogonal")
            self._style_toolbar_icon_btn(
                self.route_style_btn, "route", f"{mode_label} — {base_tip}", active=True
            )
        else:
            mode_label = tr("route_style_curve", "Curved")
            self._style_toolbar_icon_btn(
                self.route_style_btn, "bezier-curve", f"{mode_label} — {base_tip}", active=False
            )

    @Slot()
    def toggle_route_style(self):
        if not hasattr(self, "scene"):
            return
        current = getattr(self.scene, "_route_mode", "bezier")
        new_mode = "orthogonal" if current == "bezier" else "bezier"
        self.scene._route_mode = new_mode
        for conn in self.scene.connections:
            if getattr(conn, "geometry", None) is not None:
                conn.geometry._route_mode = None
                conn.graphics_object.set_geometry_changed()
                conn.graphics_object.update()
        self._update_route_style_btn()
        self.scene.update()
        self.save_current_diagram()

    @Slot()
    def smart_route_connections(self, silent: bool = False):
        """Enruta inteligentemente todas las conexiones evitando solapamientos y cruces sobre nodos."""
        if not hasattr(self, "scene") or not self.scene.connections:
            return

        nodes_map = self.scene.nodes
        nodes_list = list(nodes_map.values() if isinstance(nodes_map, dict) else nodes_map)
        node_rects = {}
        for n in nodes_list:
            if getattr(n.model, "name", "") == "GroupNode":
                continue
            pos = n.graphics_object.pos()
            w = max(40.0, float(n.geometry.width))
            h = max(30.0, float(n.geometry.height))
            node_rects[n] = QRectF(pos.x(), pos.y(), w, h).adjusted(-14.0, -14.0, 14.0, 14.0)

        conns = [c for c in self.scene.connections if c.is_complete]
        if not conns:
            return

        # Agrupar conexiones paralelas o bidireccionales entre el mismo par de nodos
        pair_groups = {}
        for conn in conns:
            out_n = conn.get_node(PortType.output)
            in_n = conn.get_node(PortType.input)
            key = tuple(sorted((id(out_n), id(in_n))))
            pair_groups.setdefault(key, []).append(conn)

        lane_offsets = {}
        for group in pair_groups.values():
            count = len(group)
            if count == 1:
                lane_offsets[id(group[0])] = QPointF(0.0, 0.0)
            else:
                step = 28.0
                start = -step * (count - 1) / 2.0
                for idx, conn in enumerate(group):
                    lane_offsets[id(conn)] = QPointF(0.0, start + idx * step)

        placed_handles = []
        sample_ts = [i / 16.0 for i in range(1, 16)]

        def _score_offset(conn, out_n, in_n, cand_off: QPointF):
            conn.geometry._route_offset = cand_off
            path, handle = _build_connection_path(conn.geometry, conn)
            pts = [path.pointAtPercent(t) for t in sample_ts]
            obstacle_hits = 0
            hit_rects = []
            for idx_pt, pt in enumerate(pts):
                for n, rect in node_rects.items():
                    if n is out_n or n is in_n:
                        # Penalizar si el tramo central atraviesa los propios extremos (retornos)
                        if 3 <= idx_pt <= 11 and rect.contains(pt):
                            obstacle_hits += 1
                            hit_rects.append(rect)
                        continue
                    if rect.contains(pt):
                        obstacle_hits += 1
                        hit_rects.append(rect)

            overlap_penalty = 0.0
            for prev_h in placed_handles:
                dist = math.hypot(handle.x() - prev_h.x(), handle.y() - prev_h.y())
                if dist < 24.0:
                    overlap_penalty += (24.0 - dist)

            cost = obstacle_hits * 10000.0 + overlap_penalty * 35.0 + cand_off.manhattanLength() * 0.4
            return cost, obstacle_hits, hit_rects, handle

        for conn in conns:
            conn.graphics_object.move()
            out_n = conn.get_node(PortType.output)
            in_n = conn.get_node(PortType.input)
            base_off = lane_offsets.get(id(conn), QPointF(0.0, 0.0))

            best_off = base_off
            best_cost, hits, hit_rects, best_handle = _score_offset(conn, out_n, in_n, base_off)

            if hits > 0 or best_cost >= 200.0:
                src = conn.geometry.source
                snk = conn.geometry.sink
                mid_y = (src.y() + snk.y()) * 0.5
                candidates = [base_off]
                if hits == 0:
                    # Sin obstáculos: preferir desplazamiento horizontal para mantener trazos limpios
                    for dx in (-26.0, 26.0, -52.0, 52.0, -78.0, 78.0):
                        candidates.append(QPointF(base_off.x() + dx, base_off.y()))
                if hit_rects:
                    min_top = min(r.top() for r in hit_rects)
                    max_bot = max(r.bottom() for r in hit_rects)
                    candidates.append(QPointF(base_off.x(), (min_top - 28.0) - mid_y))
                    candidates.append(QPointF(base_off.x(), (max_bot + 28.0) - mid_y))
                for dy in (-60.0, 60.0, -105.0, 105.0, -155.0, 155.0, -210.0, 210.0):
                    candidates.append(QPointF(base_off.x(), base_off.y() + dy))
                for dx in (-48.0, 48.0):
                    for dy in (-75.0, 75.0):
                        candidates.append(QPointF(dx, dy))

                for cand in candidates:
                    c_cost, _, _, c_handle = _score_offset(conn, out_n, in_n, cand)
                    if c_cost < best_cost:
                        best_cost = c_cost
                        best_off = cand
                        best_handle = c_handle

            conn.geometry._route_offset = best_off
            placed_handles.append(best_handle)
            conn.graphics_object.set_geometry_changed()
            conn.graphics_object.update()

        self.scene.update()
        self.save_current_diagram()
        if not silent and hasattr(self, "main_window") and self.main_window:
            self.main_window.statusBar().showMessage(
                tr("diagram_routes_optimized", "Connections routed cleanly.")
            )

    @Slot()
    def auto_arrange_nodes(self):
        """Organiza automáticamente los nodos del diagrama y optimiza todas las conexiones."""
        if not hasattr(self, "scene") or not self.scene.nodes:
            return

        nodes_map = self.scene.nodes
        nodes_list = [
            n for n in (nodes_map.values() if isinstance(nodes_map, dict) else nodes_map)
            if getattr(n.model, "name", "") != "GroupNode"
        ]
        if not nodes_list:
            return

        if getattr(self, "_current_diagram_type", "") == "Mind Map":
            self._auto_arrange_mindmap(nodes_list)
        else:
            self._auto_arrange_layered(nodes_list)

        for conn in self.scene.connections:
            if conn.is_complete:
                conn.graphics_object.move()

        self.smart_route_connections(silent=True)
        self.center_view()
        self.save_current_diagram()
        if hasattr(self, "main_window") and self.main_window:
            self.main_window.statusBar().showMessage(
                tr("diagram_layout_optimized", "Nodes and connections arranged cleanly.")
            )

    def _auto_arrange_layered(self, nodes_list):
        """Ordena nodos por capas topológicas reduciendo cruces de aristas."""
        children = {n: [] for n in nodes_list}
        parents = {n: [] for n in nodes_list}
        for conn in self.scene.connections:
            if not conn.is_complete:
                continue
            u = conn.get_node(PortType.output)
            v = conn.get_node(PortType.input)
            if u in children and v in parents and u is not v and v not in children[u]:
                children[u].append(v)
                parents[v].append(u)

        # Asignación de nivel tolerante a ciclos
        level = {}
        roots = [n for n in nodes_list if not parents[n]]
        if not roots:
            roots = sorted(nodes_list, key=lambda n: n.graphics_object.pos().x())[:1]

        queue = list(roots)
        for r in roots:
            level[r] = 0
        while queue:
            u = queue.pop(0)
            for v in children[u]:
                if v not in level:
                    level[v] = level[u] + 1
                    queue.append(v)
                elif level[v] < level[u] + 1 and len(parents[v]) > 1 and level[u] + 1 < len(nodes_list):
                    # Evita escalar indefinidamente en ciclos
                    if u not in parents.get(u, []):
                        level[v] = level[u] + 1
        for n in nodes_list:
            level.setdefault(n, 0)

        layers = {}
        for n, lv in level.items():
            layers.setdefault(lv, []).append(n)

        ordered_levels = sorted(layers.keys())
        for lv in ordered_levels:
            if lv == 0:
                layers[lv].sort(key=lambda n: n.graphics_object.pos().y())
            else:
                prev_rank = {}
                for prev_lv in range(lv):
                    for idx, pn in enumerate(layers.get(prev_lv, [])):
                        prev_rank[pn] = idx

                def _barycenter(node):
                    ps = [prev_rank[p] for p in parents[node] if p in prev_rank]
                    if ps:
                        return sum(ps) / len(ps)
                    return node.graphics_object.pos().y() * 0.01

                layers[lv].sort(key=_barycenter)

        gap_x = 145.0
        gap_y = 46.0
        cur_x = 0.0
        for lv in ordered_levels:
            col = layers[lv]
            max_w = max(max(80.0, float(n.geometry.width)) for n in col)
            total_h = sum(max(40.0, float(n.geometry.height)) for n in col) + gap_y * max(0, len(col) - 1)
            cur_y = -total_h * 0.5
            for n in col:
                n.graphics_object.setPos(QPointF(cur_x, cur_y))
                cur_y += max(40.0, float(n.geometry.height)) + gap_y
            cur_x += max_w + gap_x

    def _auto_arrange_mindmap(self, nodes_list):
        """Distribuye un Mapa Mental balanceando ramas izquierda/derecha sin solapamientos."""
        children_map = {n: [] for n in nodes_list}
        has_parent = set()
        for conn in self.scene.connections:
            if not conn.is_complete:
                continue
            u = conn.get_node(PortType.output)
            v = conn.get_node(PortType.input)
            if u in children_map and v in children_map and u is not v:
                children_map[u].append((conn, v))
                has_parent.add(v)

        root = next((n for n in nodes_list if getattr(n.model, "_level", 1) == 0), None)
        if root is None:
            root = next((n for n in nodes_list if n not in has_parent), nodes_list[0])

        root_pos = root.graphics_object.pos()
        root_w = float(root.geometry.width)
        root_h = float(root.geometry.height)
        gap_x = 84.0
        gap_y = 26.0

        visited = {root}

        def _subtree_height(node):
            h = max(44.0, float(node.geometry.height))
            kids = [v for _, v in children_map.get(node, []) if v not in visited]
            if not kids:
                return h
            for k in kids:
                visited.add(k)
            total_k = sum(_subtree_height(k) for k in kids) + gap_y * (len(kids) - 1)
            return max(h, total_k)

        # Separar ramas directas por lado (si todas están a la derecha y hay >=2, repartir mitad y mitad)
        root_edges = [pair for pair in children_map.get(root, []) if pair[1] is not root]
        right_kids = []
        left_kids = []
        for conn, child in root_edges:
            if conn.get_port_index(PortType.output) == 1:
                left_kids.append(child)
            else:
                right_kids.append(child)

        if not left_kids and len(right_kids) >= 2:
            half = (len(right_kids) + 1) // 2
            left_kids = right_kids[half:]
            right_kids = right_kids[:half]

        def _get_ports(n, p_type):
            attr = "output_ports" if p_type == PortType.output else "input_ports"
            val = getattr(n.state, attr, None)
            if val is None:
                return []
            return list(val()) if callable(val) else list(val)

        def _ensure_side_ports(parent_n, child_n, side_idx):
            # Reconectar al puerto izquierdo (1) o derecho (0) si cambia de lado
            for c in list(self.scene.connections):
                if c.is_complete and c.get_node(PortType.output) is parent_n and c.get_node(PortType.input) is child_n:
                    if c.get_port_index(PortType.output) != side_idx or c.get_port_index(PortType.input) != side_idx:
                        self.scene.delete_connection(c)
                        outs = _get_ports(parent_n, PortType.output)
                        ins = _get_ports(child_n, PortType.input)
                        if side_idx < len(outs) and side_idx < len(ins):
                            self.scene.create_connection(outs[side_idx], ins[side_idx])

        def _layout_branch(parent_n, kids, dir_sign, parent_center_y, anchor_x, placed):
            if not kids:
                return
            heights = []
            for k in kids:
                visited.clear()
                visited.update(placed)
                visited.add(k)
                heights.append(_subtree_height(k))
            total_h = sum(heights) + gap_y * max(0, len(kids) - 1)
            cur_y = parent_center_y - total_h * 0.5
            side_idx = 0 if dir_sign > 0 else 1

            for k, sub_h in zip(kids, heights):
                placed.add(k)
                kw = float(k.geometry.width)
                kh = float(k.geometry.height)
                kx = (anchor_x + gap_x) if dir_sign > 0 else (anchor_x - gap_x - kw)
                ky = cur_y + (sub_h - kh) * 0.5
                k.graphics_object.setPos(QPointF(kx, ky))
                _ensure_side_ports(parent_n, k, side_idx)

                sub_kids = [v for _, v in children_map.get(k, []) if v not in placed]
                next_anchor = (kx + kw) if dir_sign > 0 else kx
                _layout_branch(k, sub_kids, dir_sign, ky + kh * 0.5, next_anchor, placed)
                cur_y += sub_h + gap_y

        placed_nodes = {root}
        root_mid_y = root_pos.y() + root_h * 0.5
        _layout_branch(root, right_kids, 1.0, root_mid_y, root_pos.x() + root_w, placed_nodes)
        _layout_branch(root, left_kids, -1.0, root_mid_y, root_pos.x(), placed_nodes)

    def center_view(self):
        if hasattr(self, "scene") and self.scene.nodes:
            rect = self.scene.itemsBoundingRect()
            if not rect.isNull():
                self.view.centerOn(rect.center())
                return
        self.view.centerOn(0, 0)

    @Slot()
    def export_diagram_as_image(self):
        if not self.scene: return
        
        # Get the area occupied by all nodes
        items_rect = self.scene.itemsBoundingRect()
        if items_rect.isEmpty():
            QMessageBox.information(
                self,
                tr("export_image", "Export Image"),
                tr("diagram_export_empty", "Diagram is empty."),
            )
            return
            
        # Add some padding (20px)
        items_rect.adjust(-20, -20, 20, 20)
        
        file_path, _ = QFileDialog.getSaveFileName(
            self, tr("diagram_export_title", "Export Diagram as Image"), "", 
            "PNG Files (*.png);;All Files (*)"
        )
        
        if not file_path:
            return
            
        if not file_path.lower().endswith(".png"):
            file_path += ".png"
            
        # Create image with transparent background
        image = QImage(items_rect.size().toSize(), QImage.Format_ARGB32)
        image.fill(Qt.transparent)
        
        painter = QPainter(image)
        painter.setRenderHint(QPainter.Antialiasing)
        
        # Render the scene content within items_rect into the entire image rect
        self.scene.render(painter, QRectF(image.rect()), items_rect)
        painter.end()
        
        if image.save(file_path):
            QMessageBox.information(
                self,
                tr("export_image", "Export Image"),
                tr("diagram_export_success", "Diagram exported successfully to:\n{path}").format(path=file_path),
            )
        else:
            QMessageBox.critical(
                self,
                tr("error", "Error"),
                tr("diagram_export_error", "Could not save the image. Check permissions."),
            )

    @Slot()
    def perform_delete(self):
        paths_to_delete = list(self._diagrams_to_delete)
        single_name = self._confirm_name_text
        deleted_names = []

        if paths_to_delete:
            try:
                for path in paths_to_delete:
                    if path and os.path.exists(path):
                        os.remove(path)
                        deleted_names.append(os.path.basename(path))
            except Exception as e:
                QMessageBox.critical(
                    self,
                    tr("error", "Error"),
                    tr("diagram_delete_error", "Could not delete diagram: {error}").format(error=e),
                )
                return

            if self.current_diagram_file in paths_to_delete:
                self.current_diagram_file = None
                self.clear_scene()

            self.load_diagrams_from_dir()

        self.cancel_delete()
        self._update_selection_controls()

        deleted_count = len(deleted_names)
        if deleted_count:
            name_for_msg = single_name or deleted_names[0]
            msg = (
                tr("diagram_deleted_name").format(name=name_for_msg)
                if deleted_count == 1
                else tr("diagrams_deleted_count").format(count=deleted_count)
            )
            if hasattr(self.main_window, "show_snackbar"):
                self.main_window.show_snackbar(msg, 2500)
            elif hasattr(self.main_window, "statusBar"):
                self.main_window.statusBar().showMessage(msg, 2500)

    def eventFilter(self, source, event):
        if hasattr(self, "view") and source is self.view.viewport() and event.type() == QEvent.MouseButtonDblClick:
            scene_pos = self.view.mapToScene(event.pos())
            for node in reversed(list(self.scene.nodes.values())):
                if node.model.name == "MindMapNode" and node.graphics_object.sceneBoundingRect().contains(scene_pos):
                    self.edit_mindmap_node(node.model, node)
                    return True
        if source is self.diagrams_list and event.type() == QEvent.KeyPress:
            if event.key() == Qt.Key_Delete:
                checked_items = self._get_checked_items(visible_only=True)
                if checked_items:
                    self._prompt_delete_items(checked_items)
                    return True
                current = self.diagrams_list.currentItem()
                if current is not None:
                    self._prompt_delete_items([current])
                    return True
        return super().eventFilter(source, event)

    @Slot()
    def cancel_delete(self):
        self._diagrams_to_delete = []
        self._confirm_mode = None
        self._confirm_name_text = ""
        self._confirm_count = 0
        self.confirmation_widget.setVisible(False)

    @Slot(object)
    def on_node_created(self, node):
        if node.model.name == "GroupNode":
            node.graphics_object.setZValue(-10)
        elif node.model.name == "MindMapNode" and len(self.scene.nodes) == 1:
            node.model._level = 0
            node.model._color = MINDMAP_ROOT_COLOR
            self._resize_mindmap_node(node.model, node)
        self.save_current_diagram()

    def _resize_mindmap_node(self, model, node):
        w, h = compute_mindmap_node_size(getattr(model, "_text", "Idea"), getattr(model, "_level", 1))
        model._widget.resize(w, h)
        node.geometry.recalculate_size()
        node.graphics_object.set_geometry_changed()
        node.graphics_object.move_connections()
        node.graphics_object.update()

    def edit_mindmap_node(self, model, node):
        text, ok = QInputDialog.getMultiLineText(
            self,
            tr("mindmap_edit_text", "Edit Text"),
            tr("mindmap_text_prompt", "Idea text:"),
            getattr(model, "_text", ""),
        )
        if ok and text.strip():
            model._text = text.strip()
            self._resize_mindmap_node(model, node)
            self.save_current_diagram()

    def set_mindmap_color(self, model, node, color_hex):
        model._color = color_hex
        node.graphics_object.update()
        for conn in self.scene.connections:
            conn.graphics_object.update()
        self.save_current_diagram()

    def add_mindmap_child(self, parent_model, parent_node):
        text, ok = QInputDialog.getMultiLineText(
            self,
            tr("mindmap_add_child", "Add Child Idea"),
            tr("mindmap_text_prompt", "Idea text:"),
            "",
        )
        if not ok or not text.strip():
            return

        parent_level = int(getattr(parent_model, "_level", 1))
        child_level = parent_level + 1
        existing_out = sum(
            1 for c in self.scene.connections if c.get_node(PortType.output) is parent_node
        )
        if parent_level == 0:
            branch_color = MINDMAP_BRANCH_COLORS[existing_out % len(MINDMAP_BRANCH_COLORS)]
        else:
            branch_color = getattr(parent_model, "_color", MINDMAP_BRANCH_COLORS[0]) or MINDMAP_BRANCH_COLORS[0]

        child_node = self.scene.create_node(MindMapNodeModel)
        child_model = child_node.model
        child_model._text = text.strip()
        child_model._level = child_level
        child_model._color = branch_color
        self._resize_mindmap_node(child_model, child_node)
        w, h = child_model._widget.width(), child_model._widget.height()

        parent_pos = parent_node.graphics_object.pos()
        if parent_level == 0:
            dir_x = 1 if existing_out % 2 == 0 else -1
        else:
            dir_x = -1 if parent_pos.x() < -40 else 1

        out_idx = 0 if dir_x == 1 else 1
        in_idx = 0 if dir_x == 1 else 1
        same_side_nodes = [
            c.get_node(PortType.input)
            for c in self.scene.connections
            if c.get_node(PortType.output) is parent_node
            and c.get_port_index(PortType.output) == out_idx
            and c.get_node(PortType.input) is not None
        ]

        dx = (parent_node.geometry.size.width() + 78) if dir_x == 1 else -(w + 40 + 78)
        if not same_side_nodes:
            target_y = parent_pos.y()
        else:
            max_bottom = max(
                n.graphics_object.pos().y() + n.geometry.size.height()
                for n in same_side_nodes
            )
            target_y = max_bottom + 24

        child_node.graphics_object.setPos(QPointF(parent_pos.x() + dx, target_y))

        def _get_ports(n, p_type):
            attr = "output_ports" if p_type == PortType.output else "input_ports"
            val = getattr(n.state, attr, None)
            if val is None:
                return []
            return list(val()) if callable(val) else list(val)

        outs = _get_ports(parent_node, PortType.output)
        ins = _get_ports(child_node, PortType.input)
        if out_idx < len(outs) and in_idx < len(ins):
            self.scene.create_connection(outs[out_idx], ins[in_idx])
        self.save_current_diagram()

    def set_group_border(self, model, style, node):
        model._border_style = style
        node.graphics_object.update()
        self.save_current_diagram()

    def rename_generic_node(self, model, node):
        text, ok = QInputDialog.getText(
            self,
            tr("rename_node", "Rename Node"),
            tr("new_text_prompt", "New text:"),
            QLineEdit.Normal,
            model._name,
        )
        if ok and text:
            model._name = text
            node.graphics_object.update()
            self.save_current_diagram()

    def rename_group(self, model, node):
        text, ok = QInputDialog.getText(
            self,
            tr("rename_group", "Rename Group"),
            tr("group_name_prompt", "Group title:"),
            QLineEdit.Normal,
            getattr(model, "_name", ""),
        )
        if ok and text.strip():
            model._name = text.strip()
            node.graphics_object.update()
            self.save_current_diagram()

    def show_node_context_menu(self, node, pos, screen_pos):
        menu = QMenu(self)
        model = node.model

        if model.name == "MindMapNode":
            edit_act = menu.addAction(tr("mindmap_edit_text", "Edit Text"))
            edit_act.triggered.connect(lambda: self.edit_mindmap_node(model, node))

            add_child_act = menu.addAction(tr("mindmap_add_child", "Add Child Idea"))
            add_child_act.triggered.connect(lambda: self.add_mindmap_child(model, node))

            color_menu = menu.addMenu(tr("mindmap_branch_color", "Branch Color"))
            palette = [MINDMAP_ROOT_COLOR] + [c for c in MINDMAP_BRANCH_COLORS if c != MINDMAP_ROOT_COLOR]
            for color_hex in palette:
                act = color_menu.addAction(color_hex)
                act.setCheckable(True)
                act.setChecked(getattr(model, "_color", "") == color_hex)
                act.triggered.connect(lambda chk=False, c=color_hex: self.set_mindmap_color(model, node, c))

            menu.addSeparator()
            delete_action = menu.addAction(tr("delete_node", "Delete Node"))
            delete_action.triggered.connect(lambda: self.scene.remove_node(node))
            menu.exec(screen_pos)
            return

        if model.name in ["DiamondNode", "CircleNode"]:
            rename_act = menu.addAction(tr("mindmap_edit_text", "Edit Text"))
            rename_act.triggered.connect(lambda: self.rename_generic_node(model, node))
            menu.addSeparator()
            delete_action = menu.addAction(tr("delete_node", "Delete Node"))
            delete_action.triggered.connect(lambda: self.scene.remove_node(node))
            menu.exec(screen_pos)
            return

        if model.name == "GroupNode":
            border_menu = menu.addMenu(tr("border_style", "Border Style"))
            solid_act = border_menu.addAction(tr("border_solid", "Solid"))
            solid_act.setCheckable(True)
            solid_act.setChecked(model._border_style == 'solid')
            solid_act.triggered.connect(lambda: self.set_group_border(model, 'solid', node))
            
            dashed_act = border_menu.addAction(tr("border_dashed", "Dashed"))
            dashed_act.setCheckable(True)
            dashed_act.setChecked(model._border_style == 'dashed')
            dashed_act.triggered.connect(lambda: self.set_group_border(model, 'dashed', node))
            
            rename_act = menu.addAction(tr("rename_group", "Rename Group"))
            rename_act.triggered.connect(lambda: self.rename_group(model, node))
            
            menu.addSeparator()
            delete_action = menu.addAction(tr("delete_group", "Delete Group"))
            delete_action.triggered.connect(lambda: self.scene.remove_node(node))
            menu.exec(screen_pos)
            return
        
        # Ports Customization
        for pt_key, pt_default, pt in [
            ("ports_input", "Input Ports", PortType.input),
            ("ports_output", "Output Ports", PortType.output),
        ]:
            pt_menu = menu.addMenu(tr(pt_key, pt_default))
            num = model.num_ports[pt]
            for i in range(num):
                port_menu = pt_menu.addMenu(tr("port_label", "Port {index}").format(index=i))
                
                # Shape action group
                shape_menu = port_menu.addMenu(tr("port_shape", "Shape"))
                for s in ['circle', 'arrow', 'many']:
                    checked = model._port_config[pt].get(i, {}).get('shape', 'circle') == s
                    act = shape_menu.addAction(tr(f"shape_{s}", s.capitalize()))
                    act.setCheckable(True)
                    act.setChecked(checked)
                    act.triggered.connect(lambda chk=False, p=pt, idx=i, val=s: self.set_port_config(model, p, idx, 'shape', val))
                
                # Line style (only for output)
                if pt == PortType.output:
                    line_menu = port_menu.addMenu(tr("port_line_style", "Line Style"))
                    for ls in ['solid', 'dashed', 'dotted']:
                        checked = model._port_config[pt].get(i, {}).get('line_style', 'solid') == ls
                        act = line_menu.addAction(tr(f"line_{ls}", ls.capitalize()))
                        act.setCheckable(True)
                        act.setChecked(checked)
                        act.triggered.connect(lambda chk=False, p=pt, idx=i, val=ls: self.set_port_config(model, p, idx, 'line_style', val))

        menu.addSeparator()
        delete_action = menu.addAction(tr("delete_node", "Delete Node"))
        delete_action.triggered.connect(lambda: self.scene.delete_node(node))
        
        menu.exec(screen_pos)

    def set_port_config(self, model, port_type, index, key, value):
        if index not in model._port_config[port_type]:
            model._port_config[port_type][index] = {}
        model._port_config[port_type][index][key] = value
        # Trigger redraw
        self.scene.update()
        for conn in self.scene.connections:
             conn.graphics_object.update()
        self.save_current_diagram()

    @Slot(QListWidgetItem)
    def _prompt_rename_diagram(self, item):
        if not item:
            return
        old_path = item.data(Qt.UserRole)
        if not old_path or not os.path.exists(old_path):
            return

        old_name = self._get_item_filename(item)
        new_name, ok = QInputDialog.getText(
            self,
            tr("rename_diagram", "Rename Diagram"),
            tr("diagram_name_prompt", "New diagram name:"),
            QLineEdit.Normal,
            old_name,
        )
        if not ok:
            return

        new_name = (new_name or "").strip()
        if not new_name:
            return
        if not new_name.lower().endswith(".json"):
            new_name += ".json"
        if new_name == ".json":
            return

        old_dir = os.path.dirname(old_path)
        new_path = os.path.join(old_dir, new_name)
        if new_path == old_path:
            return

        if os.path.exists(new_path):
            QMessageBox.warning(
                self,
                tr("warning", "Warning"),
                tr("diagram_already_exists", "Diagram '{name}' already exists.").format(name=new_name),
            )
            return

        try:
            os.rename(old_path, new_path)
        except Exception as e:
            QMessageBox.critical(
                self,
                tr("error", "Error"),
                tr("diagram_rename_error", "Could not rename diagram: {error}").format(error=e),
            )
            return

        item.setData(Qt.UserRole, new_path)
        item.setData(Qt.UserRole + 1, new_name)
        if self.current_diagram_file == old_path:
            self.current_diagram_file = new_path

        row_widget = self.diagrams_list.itemWidget(item)
        if row_widget is not None:
            name_label = getattr(row_widget, "name_label", None) or row_widget.findChild(
                QLabel, "diagram_name_label"
            )
            if name_label is not None:
                name_label.setText(new_name)
