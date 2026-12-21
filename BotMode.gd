extends RefCounted

class_name BotMode

## bsky bot capture mode.
## godot --resolution 240x176 --write-movie OUTDIR/f.png --fixed-fps 30 -- --bot X Y OUTDIR
## writes OUTDIR/room.png + OUTDIR/room_clean.png + OUTDIR/meta.json, then quits after the footage is recorded.

const SETTLE_TIME = 1.5
const FOOTAGE_TIME = 30.0
const CENTER_BIAS = 0.7

static var _args: PackedStringArray = OS.get_cmdline_user_args()

static var enabled: bool:
	get:
		return _args.has("--bot")

static var coords: Vector3i:
	get:
		var i = _args.find("--bot")
		return Vector3i(int(_args[i + 1]), int(_args[i + 2]), 0)

static var out_dir: String:
	get:
		return _args[_args.find("--bot") + 3]

static func capture(world: InfiniteWorld) -> void:
	var tree := world.get_tree()
	var room: RandomRoom = world.active_map
	if !room.generated:
		await room.generation_finished

	var player := world.player
	world.pause_screen_layer.process_mode = Node.PROCESS_MODE_DISABLED

	# no flashing exit arrows
	for arrow in [room.west_arrow, room.east_arrow, room.north_arrow, room.south_arrow]:
		arrow.set_physics_process(false)
		arrow.hide()

	await tree.create_timer(SETTLE_TIME).timeout

	# clean screenshot, nobody in the room
	await RenderingServer.frame_post_draw
	world.get_viewport().get_texture().get_image().save_png(out_dir.path_join("room_clean.png"))

	# screenshot: player standing on a random reachable tile, facing a random way.
	# at 0, 0 he stays where the game starts him
	player.modulate.a = 1.0
	player.show()
	if room.room_coords != Vector3i.ZERO:
		var cells := reachable_cells(room)
		# leans toward the middle of the room: usually the most central of 3 random tiles
		var center := Vector2()
		for cell in cells:
			center += Vector2(cell)
		center /= cells.size()
		var cell_pick: Vector2i = cells[randi() % cells.size()]
		if randf() < CENTER_BIAS:
			for i in 2:
				var other: Vector2i = cells[randi() % cells.size()]
				if Vector2(other).distance_squared_to(center) < Vector2(cell_pick).distance_squared_to(center):
					cell_pick = other
		var start: Vector2 = room.cell_to_world(cell_pick) + Vector2(0, 8)
		player.global_position = start
		player.set_flip(-1 if randf() < 0.5 else 1)
		await wander(player)
		# usually ends up looking toward the middle too
		var toward_center: float = sign(room.cell_to_world(Vector2i(center)).x - player.global_position.x)
		if toward_center != 0 and randf() < CENTER_BIAS:
			player.set_flip(toward_center)
		# wandered off somewhere he shouldn't be (out an exit)? put him back
		var cell := Vector2i(((player.global_position - Vector2(0, 8) - room.floor_tiles.global_position) / RandomRoom.CELL_SIZE).round())
		if !(cell in cells):
			player.global_position = start
	await tree.create_timer(0.25).timeout
	await RenderingServer.frame_post_draw

	var image := world.get_viewport().get_texture().get_image()
	image.save_png(out_dir.path_join("room.png"))

	# footage: he just stands there
	var player_pos: Vector2 = player.get_global_transform_with_canvas().origin

	var memory: VisitedRoomMemory = VisitedRoomMemory.from_room(room)
	var meta = {
		"x": room.room_coords.x,
		"y": room.room_coords.y,
		"amplitude": memory.amplitude,
		"num_objects": memory.num_objects,
		"num_people": memory.num_people,
		"has_objects": memory.has_objects(),
		"has_music": memory.has_music(),
		"has_dialogue": memory.has_dialogue(),
		"has_door": memory.has_door(),
		"has_moving_objects": has_moving_objects(room),
		"player_x": player_pos.x,
		"player_y": player_pos.y,
		"footage_start_frame": Engine.get_process_frames(),
		"footage_time": FOOTAGE_TIME,
	}
	var file := FileAccess.open(out_dir.path_join("meta.json"), FileAccess.WRITE)
	file.store_string(JSON.stringify(meta, "\t"))
	file.close()

	await tree.create_timer(FOOTAGE_TIME + 0.5).timeout
	tree.quit()

## walks him around a little with real inputs so he ends up somewhere natural
static func wander(player: BaseObject2D) -> void:
	var tree := player.get_tree()
	# no leaving the room, no camera nudge
	player.get_component(MapTraversalComponent).area.set_deferred("monitoring", false)
	var camera := player.get_component(CameraComponent)
	if camera:
		camera.move_offset = false
	await tree.physics_frame
	var actions := ["move_left", "move_right", "move_up", "move_down"]
	for i in randi_range(2, 4):
		var held := [actions[randi() % 4]]
		if randf() < 0.3:
			held.append(actions[randi() % 4])
		for action in held:
			Input.action_press(action)
		await tree.create_timer(randf_range(0.1, 0.45)).timeout
		for action in held:
			Input.action_release(action)
		if randf() < 0.5:
			await tree.create_timer(randf_range(0.05, 0.3)).timeout
	# let him come to a stop
	await tree.create_timer(0.6).timeout

static func reachable_cells(room: RandomRoom) -> Array[Vector2i]:
	var astar := room.create_a_star()
	var reachable: Array[Vector2i] = []
	for cell in room.floor_map.used_positions():
		if cell in room.occupied_coords or !astar.is_in_boundsv(cell):
			continue
		for entrance in room.entrance_cells:
			if astar.is_in_boundsv(entrance) and astar.get_id_path(cell, entrance):
				reachable.append(cell)
				break
	if reachable.is_empty():
		reachable.append(room.closest_unoccupied_cell_to_center())
	return reachable

## true if any object or person in the room visibly animates: its two idle
## sprites are different pictures (plenty of them use the same one twice)
static func has_moving_objects(room: RandomRoom) -> bool:
	var same := {}
	for object in room.object_holder.get_children():
		if !(object is BaseObject2D) or object.sprite == null or object.sprite.sprite_frames == null:
			continue
		var frames: SpriteFrames = object.sprite.sprite_frames
		if !frames.has_animation("Idle") or frames.get_frame_count("Idle") < 2:
			continue
		var a := frames.get_frame_texture("Idle", 0)
		var b := frames.get_frame_texture("Idle", 1)
		if a == b:
			continue
		var key := [a, b]
		if !same.has(key):
			same[key] = a.get_image().get_data() == b.get_image().get_data()
		if !same[key]:
			return true
	return false
