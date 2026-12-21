extends SubViewport

func take_screenshot() -> Texture2D:
	var dir = OS.get_system_dir(OS.SYSTEM_DIR_PICTURES).path_join("carpet gallery")
	if !DirAccess.dir_exists_absolute(dir):
		DirAccess.make_dir_absolute(dir)
	var texture = get_texture()
	var image = texture.get_image()
	#image.convert(Image.FORMAT_RGBA8)
	var tex = ImageTexture.create_from_image(image)
	image.resize(image.get_width() * Config.screenshot_pixel_size, image.get_height() * Config.screenshot_pixel_size, Image.INTERPOLATE_NEAREST)
	#image.resize(30, 22, Image.INTERPOLATE_NEAREST)
	#var timestamp = ("%x" % (Time.get_unix_time_from_system()))
	var filename = "[%s, %s]" % [PersistentData.player_room_coords_2d.x, PersistentData.player_room_coords_2d.y]
	if OS.get_name() == "Web":
		var buf = image.save_png_to_buffer()
		_download_when_released(buf, filename + ".png")
	else:
		image.save_png(dir.path_join(filename + ".png")) # TODO: 3d
	return tex

## web: the browser's download can pull focus away from the game. if that
## happens while the screenshot key is still down, its release never arrives,
## the key counts as held, and the next press does nothing. so wait for the release
func _download_when_released(buf: PackedByteArray, filename: String) -> void:
	var deadline := Time.get_ticks_msec() + 1500
	while Input.is_action_pressed("tertiary") and Time.get_ticks_msec() < deadline:
		await get_tree().process_frame
	# on phones the page around the game takes it, so it can go to the photo library
	var js := "(function(){try{if(parent.carpetShot){parent.carpetShot('%s','%s');return true}}catch(e){}return false})()"
	if JavaScriptBridge.eval(js % [Marshalls.raw_to_base64(buf), filename], true):
		return
	JavaScriptBridge.download_buffer(buf, filename)
