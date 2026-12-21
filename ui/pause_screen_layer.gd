extends CanvasLayer

class_name PauseScreenLayer

signal exit_requested

@export var player: BaseObject2D
@export var camera: GoodCamera
@export var world: InfiniteWorld
#@onready var pause_screen: PauseScreen = %PauseScreen
@export var room_browser: RoomBrowser2D
@onready var pause_screen: PauseScreen = %PauseScreen
@onready var menu_screen: MenuScreen = $MenuScreen


@onready var animation_player: AnimationPlayer = $AnimationPlayer

var menu_open = false

func _ready():
	room_browser.exit.connect(_on_room_browser_exit)
	pass

func _process(delta: float) -> void:
	if !world.transitioning and !player.get_component(PlayerControlComponent).busy:
		if !menu_open:
			if Input.is_action_just_pressed("secondary"):
				menu_open = true
				player.get_component(PlayerControlComponent).busy = true
				
				animation_player.play("Pause")
			if Input.is_action_just_pressed("menu"):
				open_menu_screen.call_deferred()

func open_menu_screen():
	menu_open = true
	player.get_component(PlayerControlComponent).busy = true
	menu_screen.open()
	var selection = await menu_screen.option_selected
	if selection == "resume":
		menu_screen.close()
		menu_open = false
		player.get_component(PlayerControlComponent).busy = false
	if selection == "quit":
		exit_requested.emit()


## the map opens by itself, glides over to the room and enters it. takes no input
func travel_animation(coords: Vector3i) -> void:
	menu_open = true
	player.get_component(PlayerControlComponent).busy = true
	room_browser.locked = true
	await get_tree().create_timer(0.3).timeout
	animation_player.play("Pause")
	await get_tree().create_timer(0.3).timeout
	room_browser.shift_to(Vector2i(coords.x, coords.y))
	await get_tree().create_timer(0.3).timeout
	room_browser.enter_selected_room()
	room_browser.locked = false

func _on_room_browser_exit():
	menu_open = false
	player.get_component(PlayerControlComponent).busy = false
	animation_player.play("Unpause")
