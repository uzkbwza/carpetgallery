extends Node
@export_file var start_screen: String
@export_file var start_screen_debug: String

@onready var game_view: GameView = %GameView

func _ready() -> void:
	TouchStick.setup()
	if OS.get_name() == "Web":
		# godot's web "sample" playback starts positional sounds silent and snaps
		# the volume up a tick later, which clicks. the normal mixer doesn't
		get_tree().node_added.connect(_use_stream_playback)
	
	var screen := start_screen
	
	if Debug.enabled:
		screen = start_screen_debug
	
	if BotMode.enabled:
		PersistentData.player_room_coords = BotMode.coords
		screen = "res://screens/Game.tscn"
	
	get_viewport().gui_focus_changed.connect(_on_focus_changed)

	game_view.load_scene.call_deferred(screen)
	game_view.screen_transition_end(GameView.ScreenTransitionType.Fade)

func _on_focus_changed(node: Control) -> void:
	#print(node)
	Debug.dbg("focused", node.name)
	pass

func _use_stream_playback(node: Node) -> void:
	if node is AudioStreamPlayer2D:
		node.playback_type = AudioServer.PLAYBACK_TYPE_STREAM
