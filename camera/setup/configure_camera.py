"""Configure motionEye via ses propres fonctions (idempotent).

Exécution :  docker compose exec motioneye python3 /setup/configure_camera.py
(lit CAM_USER / CAM_PASS dans /config/camera.env)
"""
import sys

sys.argv = ["meyectl", "-c", "/etc/motioneye/motioneye.conf"]
from motioneye import meyectl  # noqa: E402

meyectl.load_settings()
meyectl.load_l10n()
from motioneye import config  # noqa: E402

env = {}
for line in open("/config/camera.env"):
    line = line.strip()
    if line and not line.startswith("#") and "=" in line:
        k, v = line.split("=", 1)
        env[k] = v

# --- comptes ---------------------------------------------------------------
main = config.get_main()
ui_main = config.main_dict_to_ui(main)
ui_main.update(
    admin_username=env["CAM_USER"],
    admin_password=env["CAM_PASS"],
    normal_username="viewer",
    normal_password=env["CAM_VIEWER_PASS"],
)
main_data = config.main_ui_to_dict(ui_main)
# API de motion joignable par le service control via le réseau interne Docker
# (non publiée sur l'hôte). motionEye ne fait qu'un setdefault : on force la valeur.
main_data["webcontrol_localhost"] = False
config.set_main(main_data)

# --- caméra ----------------------------------------------------------------
ids = config.get_camera_ids()
if 1 not in ids:
    config.add_camera({"proto": "v4l2", "path": "/dev/video0"})

cam = config.get_camera(1)
ui = config.motion_camera_dict_to_ui(cam)
ui.update(
    name="Camera",
    enabled=True,
    # capture : 720p MJPEG, peu d'images/s
    resolution="1280x720",
    framerate=4,
    rotation=0,
    auto_brightness=False,
    # flux / vue en direct
    video_streaming=True,
    streaming_framerate=3,
    streaming_quality=70,
    streaming_resolution=100,
    streaming_server_resize=False,
    streaming_port=8081,
    streaming_auth_mode="disabled",   # flux non publié hors du conteneur
    streaming_motion=False,
    # texte incrusté
    text_overlay=True,
    left_text="camera-name",
    right_text="timestamp",
    text_scale=1,
    # photos : une seule (la meilleure) par événement
    still_images=True,
    capture_mode="motion-triggered-one",
    image_file_name="%Y-%m-%d/%H-%M-%S",
    image_quality=80,
    preserve_pictures="7",
    manual_snapshots=True,
    # vidéos courtes sur mouvement
    movies=True,
    recording_mode="motion-triggered",
    movie_format="mp4",
    movie_quality=70,
    movie_file_name="%Y-%m-%d/%H-%M-%S",
    max_movie_length=30,
    preserve_movies="7",
    movie_passthrough=False,
    # détection réglée pour une pièce intérieure
    motion_detection=True,
    show_frame_changes=False,
    frame_change_threshold=0.4,       # % de l'image ; une personne au fond de la pièce ≈ 1 %
    auto_threshold_tuning=False,
    auto_noise_detect=True,
    light_switch_detect=50,           # ignore les changements brusques de lumière
    despeckle_filter=True,
    smart_mask_sluggishness=5,
    motion_mask=False,
    event_gap=10,                     # fin d'événement après 10 s sans mouvement
    pre_capture=2,
    post_capture=40,                  # 10 s à 4 i/s : vidéo continue (son synchronisé)
    minimum_motion_frames=2,          # 0,5 s à 4 i/s : réaction rapide
    # notifications : scripts/notify.sh -> appli (push)
    email_notifications_enabled=False,
    telegram_notifications_enabled=False,
    web_hook_notifications_enabled=False,
    web_hook_end_notifications_enabled=False,
    command_notifications_enabled=True,
    command_notifications_exec="/bin/sh /scripts/notify.sh",
    command_end_notifications_enabled=False,
    # fin de vidéo : ajout du son du micro (le script ignore les photos)
    command_storage_enabled=True,
    command_storage_exec="/bin/sh /scripts/addaudio.sh %f",
    upload_enabled=False,
    working_schedule=False,
)
config.set_camera(1, config.motion_camera_ui_to_dict(ui, cam))
print("OK: camera 1 configurée")
