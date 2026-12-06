import os
import random
import carla
import numpy as np
import cv2


# Lista de escenarios a simular (puedes ampliar esta lista hasta 50 o generarla en bucle)
SCENARIOS = [
    {
        "filename": "video_001.mp4",
        "cam_pos": (10.0, 5.0, 2.5),
        "cam_rot": (-12.0, -35.0, 0.0),  # pitch, yaw, roll
        "num_vehicles": 10,
        "num_walkers": 8,
        "vehicle_speed_diff_pct": 5.0,   # positivo = más lento que el límite; negativo = más rápido
        "walker_speed": 1.3,             # m/s
        "frames": 100,
    },
    {
        "filename": "video_002.mp4",
        "cam_pos": (10.0, 5.0, 4.0),
        "cam_rot": (-20.0, -25.0, 0.0),
        "num_vehicles": 18,
        "num_walkers": 15,
        "vehicle_speed_diff_pct": -15.0,
        "walker_speed": 1.8,
        "frames": 10,
    },
]


def spawn_vehicles(world, client, tm, count: int, speed_diff_pct: float):
    bp_lib = world.get_blueprint_library()
    vehicle_bps = [
        bp for bp in bp_lib.filter("vehicle.*")
        if int(bp.get_attribute("number_of_wheels")) == 4
    ] or list(bp_lib.filter("vehicle.*"))

    spawn_points = list(world.get_map().get_spawn_points())
    random.shuffle(spawn_points)

    vehicles = []
    batch = []
    for sp in spawn_points[:count]:
        bp = random.choice(vehicle_bps)
        if bp.has_attribute("color"):
            bp.set_attribute("color", random.choice(bp.get_attribute("color").recommended_values))
        batch.append(
            carla.command.SpawnActor(bp, sp).then(
                carla.command.SetAutopilot(carla.command.FutureActor, True, tm.get_port())
            )
        )

    for res in client.apply_batch_sync(batch, do_tick=False):
        if not res.error:
            veh = world.get_actor(res.actor_id)
            if veh is not None:
                tm.vehicle_percentage_speed_difference(veh, speed_diff_pct)
                vehicles.append(veh)

    return vehicles


def spawn_walkers(world, count: int, max_speed: float):
    bp_lib = world.get_blueprint_library()
    walker_bps = list(bp_lib.filter("walker.pedestrian.*"))
    controller_bp = bp_lib.find("controller.ai.walker")

    walkers = []
    controllers = []

    for _ in range(count):
        loc = None
        for _ in range(10):
            candidate = world.get_random_location_from_navigation()
            if candidate is not None:
                loc = candidate
                break
        if loc is None:
            continue

        w_bp = random.choice(walker_bps)
        walker = world.try_spawn_actor(w_bp, carla.Transform(loc))
        if walker is None:
            continue

        controller = world.try_spawn_actor(controller_bp, carla.Transform(), attach_to=walker)
        if controller is None:
            walker.destroy()
            continue

        walkers.append(walker)
        controllers.append(controller)

    world.tick()

    for controller in controllers:
        controller.start()
        dest = world.get_random_location_from_navigation()
        if dest is not None:
            controller.go_to_location(dest)
        controller.set_max_speed(max_speed)

    return walkers, controllers


def cleanup_actors(client, camera, controllers, walkers, vehicles):
    if camera is not None:
        camera.stop()
        camera.destroy()

    for ctrl in controllers:
        try:
            ctrl.stop()
        except Exception:
            pass

    actor_ids = (
        [c.id for c in controllers if c.is_alive]
        + [w.id for w in walkers if w.is_alive]
        + [v.id for v in vehicles if v.is_alive]
    )
    if actor_ids:
        client.apply_batch_sync([carla.command.DestroyActor(aid) for aid in actor_ids])


def render_videos(scenarios, out_folder="videos_carla", width=640, height=480, fps=20):
    os.makedirs(out_folder, exist_ok=True)

    client = carla.Client("localhost", 2000)
    client.set_timeout(60.0)

    world = client.get_world()
    tm = client.get_trafficmanager()
    tm.set_synchronous_mode(True)
    tm.set_random_device_seed(42)

    original_settings = world.get_settings()
    settings = world.get_settings()
    settings.synchronous_mode = True
    settings.fixed_delta_seconds = 1.0 / fps
    world.apply_settings(settings)

    fourcc = cv2.VideoWriter_fourcc(*"mp4v")

    try:
        for idx, cfg in enumerate(scenarios, start=1):
            out_path = os.path.join(out_folder, cfg["filename"])
            writer = cv2.VideoWriter(out_path, fourcc, fps, (width, height))

            vehicles = spawn_vehicles(
                world, client, tm,
                count=cfg["num_vehicles"],
                speed_diff_pct=cfg["vehicle_speed_diff_pct"],
            )
            walkers, controllers = spawn_walkers(
                world,
                count=cfg["num_walkers"],
                max_speed=cfg["walker_speed"],
            )

            cam_bp = world.get_blueprint_library().find("sensor.camera.rgb")
            cam_bp.set_attribute("image_size_x", str(width))
            cam_bp.set_attribute("image_size_y", str(height))
            cam_bp.set_attribute("fov", str(cfg.get("fov", 90)))

            x, y, z = cfg["cam_pos"]
            pitch, yaw, roll = cfg["cam_rot"]
            cam_transform = carla.Transform(
                carla.Location(x=x, y=y, z=z),
                carla.Rotation(pitch=pitch, yaw=yaw, roll=roll),
            )
            camera = world.spawn_actor(cam_bp, cam_transform)

            written = {"count": 0}
            target = cfg["frames"]

            def on_frame(image):
                if written["count"] < target:
                    arr = np.frombuffer(image.raw_data, dtype=np.uint8).reshape((image.height, image.width, 4))
                    writer.write(arr[:, :, :3])
                    written["count"] += 1

            camera.listen(on_frame)

            for _ in range(target + 2):
                world.tick()

            writer.release()
            print(f"[{idx}/{len(scenarios)}] Generado {out_path} ({written['count']} frames)")

            cleanup_actors(client, camera, controllers, walkers, vehicles)
            world.tick()

    finally:
        world.apply_settings(original_settings)
        tm.set_synchronous_mode(False)


if __name__ == "__main__":
    render_videos(SCENARIOS, width=640, height=480, fps=20)