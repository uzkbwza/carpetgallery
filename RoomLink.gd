extends RefCounted

class_name RoomLink

## web build: ?room=X,Y in the page address is a link to that room.
## the title screen works as always. picking start puts you in the room you were
## last in (0, 0 the first time), then the map opens by itself and travels there.

## the room still to travel to once the game is up, or null
static var pending = null
static var _used := false

## called when the game is started from the title screen. only the first start
## follows the link
static func start_travel() -> void:
	if _used:
		return
	_used = true
	var coords = get_coords()
	if coords != null and coords != PersistentData.player_room_coords:
		pending = coords

## Vector3i, or null when there's no (valid) room in the address
static func get_coords():
	if !OS.has_feature("web"):
		# desktop, for testing: -- --room X Y
		var args = OS.get_cmdline_user_args()
		var i = args.find("--room")
		if i != -1 and args.size() > i + 2:
			return Vector3i(int(args[i + 1]), int(args[i + 2]), 0)
		return null
	var search = JavaScriptBridge.eval("window.location.search", true)
	if !(search is String):
		return null
	for pair in search.trim_prefix("?").split("&", false):
		var kv = pair.split("=")
		if kv.size() != 2 or kv[0] != "room":
			continue
		var xy = kv[1].uri_decode().split(",")
		if xy.size() == 2 and xy[0].strip_edges().is_valid_int() and xy[1].strip_edges().is_valid_int():
			return Vector3i(xy[0].to_int(), xy[1].to_int(), 0)
	return null
