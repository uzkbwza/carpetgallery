extends RefCounted

class_name TouchStick

## link to the web page's touch controls (web/shell.html).
## the page calls window.carpetStick(x, y) with the joystick: direction and
## how far it's pushed (0 to 1); zero means nobody is touching it.
## the game sets window.carpetMode so the page can show the right controls:
## "walk" (joystick, interact / map), "talk" (dialogue), "menu" (pause, map), "title"

static var vector := Vector2.ZERO
static var _callback
static var _mode := ""

static func setup() -> void:
	if OS.get_name() != "Web":
		return
	_callback = JavaScriptBridge.create_callback(_on_stick)
	JavaScriptBridge.get_interface("window").carpetStick = _callback
	set_mode("title")

static func _on_stick(args: Array) -> void:
	vector = Vector2(float(args[0]), float(args[1])).limit_length(1.0)

static func set_mode(mode: String) -> void:
	if mode == _mode or OS.get_name() != "Web":
		return
	_mode = mode
	JavaScriptBridge.eval("window.carpetMode = '%s'" % mode, true)
