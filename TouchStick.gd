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
static var _wanted := ""
static var _typing: LineEdit
static var _typing_mode := "nums"
static var _type_callback

static func setup() -> void:
	if OS.get_name() != "Web":
		return
	_callback = JavaScriptBridge.create_callback(_on_stick)
	JavaScriptBridge.get_interface("window").carpetStick = _callback
	_type_callback = JavaScriptBridge.create_callback(_on_type)
	JavaScriptBridge.get_interface("window").carpetType = _type_callback
	set_mode("title")

static func _on_stick(args: Array) -> void:
	vector = Vector2(float(args[0]), float(args[1])).limit_length(1.0)

static func set_mode(mode: String) -> void:
	_wanted = mode
	if is_instance_valid(_typing):
		mode = _typing_mode
	if mode == _mode or OS.get_name() != "Web":
		return
	_mode = mode
	JavaScriptBridge.eval("window.carpetMode = '%s'" % mode, true)

## a text box that wants typing. "nums": the page shows a number pad and its
## keys land here (window.carpetType). "text": the page shows a real text box
## for the phone's own keyboard and sends what's in it. null when the box is done
static func typing(box: LineEdit, mode := "nums") -> void:
	_typing = box
	_typing_mode = mode
	set_mode(_wanted)

static func _on_type(args: Array) -> void:
	if !is_instance_valid(_typing):
		return
	var key := str(args[0])
	if key == "set":
		_typing.text = str(args[1])
		_typing.caret_column = _typing.text.length()
	elif key == "enter":
		_typing.text_submitted.emit(_typing.text)
	elif key == "back":
		var at := _typing.caret_column
		if at > 0:
			_typing.text = _typing.text.erase(at - 1)
			_typing.caret_column = at - 1
	else:
		_typing.insert_text_at_caret(key)
