import os
import random
import carla
import numpy as np
import cv2


def build_unique_scenarios(world, total_videos: int = 50, seed: int = 2026):
    """Genera total_videos escenarios asegurándose de que cada uno tenga parámetros distintos."""
    rng = random.Random(seed)
    spawn_points = list(world.get_map().get_spawn_points())

    scenarios = []
    seen_signatures = set()

    # Perfiles base para cubrir distintos regímenes de tráfico y encuadre
    density_modes = ["bajo", "medio", "alto", "mixto"]
    camera_modes = ["cerca_baja", "media_lateral", "elevada_cruce", "gran_angular"]
    speed_modes = ["lento", "normal", "rapido", "variable"]

    attempts = 0
    max_attempts = total_videos * 20

    while len(scenarios) < total_videos and attempts < max_attempts:
        attempts += 1
        idx = len(scenarios) + 1

        d_mode = density_modes[(idx - 1) % len(density_modes)]
        c_mode = camera_modes[(idx - 1) % len(camera_modes)]
        s_mode = speed_modes[(idx - 1) % len(speed_modes)]

        # 1. Cantidad de coches y peatones según perfil + variación
        if d_mode == "bajo":
            num_vehicles = rng.randint(4, 10)
            num_walkers = rng.randint(2, 8)
        elif d_mode == "medio":
            num_vehicles = rng.randint(11, 18)
            num_walkers = rng.randint(8, 16)
        elif d_mode == "alto":
            num_vehicles = rng.randint(19, 28)
            num_walkers = rng.randint(15, 24)
        else:  # mixto: muchos peatones / pocos coches o viceversa
            if idx % 2 == 0:
                num_vehicles = rng.randint(5, 10)
                num_walkers = rng.randint(16, 24)
            else:
                num_vehicles = rng.randint(18, 26)
                num_walkers = rng.randint(3, 8)

        # 2. Velocidades (vehículos en % diferencia vs límite; peatones en m/s)
        if s_mode == "lento":
            veh_speed_diff = round(rng.uniform(5.0, 20.0), 1)
            walker_speed = round(rng.uniform(0.8, 1.2), 2)
        elif s_mode == "normal":
            veh_speed_diff = round(rng.uniform(-5.0, 5.0), 1)
            walker_speed = round(rng.uniform(1.2, 1.6), 2)
        elif s_mode == "rapido":
            veh_speed_diff = round(rng.uniform(-25.0, -8.0), 1)
            walker_speed = round(rng.uniform(1.6, 2.2), 2)
        else:  # variable
            veh_speed_diff = round(rng.uniform(-22.0, 18.0), 1)
            walker_speed = round(rng.uniform(0.9, 2.1), 2)

        # 3. Posición y ángulo de la cámara
        if spawn_points:
            sp = rng.choice(spawn_points)
            base_x = sp.location.x + rng.uniform(-6.0, 6.0)
            base_y = sp.location.y + rng.uniform(-6.0, 6.0)
            base_z = sp.location.z
            base_yaw = sp.rotation.yaw
        else:
            base_x = rng.uniform(-60.0, 60.0)
            base_y = rng.uniform(-60.0, 60.0)
            base_z = 0.0
            base_yaw = 0.0

        if c_mode == "cerca_baja":
            z_offset = round(rng.uniform(1.8, 2.8), 2)
            pitch = round(rng.uniform(-14.0, -5.0), 1)
            yaw = round(rng.uniform(-180.0, 180.0), 1)
            roll = round(rng.uniform(-2.0, 2.0), 1)
            fov = rng.choice([75, 80, 85])
        elif c_mode == "media_lateral":
            z_offset = round(rng.uniform(2.8, 4.0), 2)
            pitch = round(rng.uniform(-20.0, -10.0), 1)
            yaw = round((base_yaw + rng.choice([-90.0, -45.0, 45.0, 90.0]) + rng.uniform(-15.0, 15.0) + 180.0) % 360.0 - 180.0, 1)
            roll = round(rng.uniform(-1.5, 1.5), 1)
            fov = rng.choice([85, 90, 95])
        elif c_mode == "elevada_cruce":
            z_offset = round(rng.uniform(4.0, 5.8), 2)
            pitch = round(rng.uniform(-32.0, -18.0), 1)
            yaw = round(rng.uniform(-180.0, 180.0), 1)
            roll = 0.0
            fov = rng.choice([80, 90])
        else:  # gran_angular
            z_offset = round(rng.uniform(2.2, 4.5), 2)
            pitch = round(rng.uniform(-24.0, -8.0), 1)
            yaw = round(rng.uniform(-180.0, 180.0), 1)
            roll = round(rng.uniform(-3.0, 3.0), 1)
            fov = rng.choice([95, 100, 105])

        cam_pos = (round(base_x, 2), round(base_y, 2), round(base_z + z_offset, 2))
        cam_rot = (pitch, yaw, roll)
        frames = rng.choice([100, 120, 140])

        # Firma redondeada para garantizar que cada vídeo tenga algo distinto
        signature = (
            round(cam_pos[0], 1),
            round(cam_pos[1], 1),
            round(cam_pos[2], 1),
            round(cam_rot[0], 0),
            round(cam_rot[1], 0),
            num_vehicles,
            num_walkers,
            round(veh_speed_diff, 0),
            round(walker_speed, 1),
            fov,
        )

        if signature in seen_signatures:
            continue
        seen_signatures.add(signature)

        filename = (
            f"vid_{idx:03d}_v{num_vehicles:02d}_w{num_walkers:02d}_"
            f"p{int(pitch)}_y{int(yaw)}_vd{int(veh_speed_diff)}_ws{walker_speed:.1f}.mp4"
        )

        scenarios.append({
            "index": idx,
            "filename": filename,
            "cam_pos": cam_pos,
            "cam_rot": cam_rot,
            "fov": fov,
            "num_vehicles": num_vehicles,
            "num_walkers": num_walkers,
            "vehicle_speed_diff_pct": veh_speed_diff,
            "walker_speed": walker_speed,
            "frames": frames,
        })

    return scenarios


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


def render_batch(total_videos: int = 50, out_folder: str = "videos_carla_50", width: int = 960, height: int = 540, fps: int = 20):
    os.makedirs(out_folder, exist_ok=True)

    client = carla.Client("localhost", 2000)
    client.set_timeout(45.0)

    world = client.get_world()
    tm = client.get_trafficmanager()
    tm.set_synchronous_mode(True)
    tm.set_random_device_seed(2026)

    original_settings = world.get_settings()
    settings = world.get_settings()
    settings.synchronous_mode = True
    settings.fixed_delta_seconds = 1.0 / fps
    world.apply_settings(settings)

    scenarios = build_unique_scenarios(world, total_videos=total_videos, seed=2026)
    fourcc = cv2.VideoWriter_fourcc(*"mp4v")

    try:
        for cfg in scenarios:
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
            cam_bp.set_attribute("fov", str(cfg["fov"]))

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
            print(
                f"[{cfg['index']}/{total_videos}] {cfg['filename']} | "
                f"pos={cfg['cam_pos']} rot={cfg['cam_rot']} fov={cfg['fov']} | "
                f"coches={len(vehicles)} peatones={len(walkers)} | "
                f"vd={cfg['vehicle_speed_diff_pct']}% ws={cfg['walker_speed']} m/s | "
                f"frames={written['count']}"
            )

            cleanup_actors(client, camera, controllers, walkers, vehicles)
            world.tick()

    finally:
        world.apply_settings(original_settings)
        tm.set_synchronous_mode(False)


if __name__ == "__main__":
    render_batch(total_videos=50, out_folder="videos_carla_50", width=960, height=540, fps=20)