"""Drive manually while CARLA's native spectator renders the scene.

No RGB/depth/segmentation sensors: avoids the observed PixelReader crash path.
This is a workaround, not a repair of CARLA's C++ camera implementation.
"""
import argparse
import os
import sys


def run():
    import carla
    import pygame
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--host',default=os.getenv('CARLA_HOST','127.0.0.1'))
    parser.add_argument('--port',type=int,default=int(os.getenv('CARLA_PORT','2000')))
    args=parser.parse_args()
    client=carla.Client(args.host,args.port);client.set_timeout(5)
    world=client.get_world()
    if world.get_settings().synchronous_mode:raise RuntimeError('World is in sync mode; close its current tick owner first')
    player=None
    pygame.init()
    window=pygame.display.set_mode((640,170));pygame.display.set_caption('ScenarioForge · Manual keys · scene in CARLA')
    font=pygame.font.Font(None,26);clock=pygame.time.Clock()
    try:
        bp=world.get_blueprint_library().find('vehicle.tesla.model3');bp.set_attribute('role_name','hero')
        for tf in world.get_map().get_spawn_points():
            tf.location.z+=.8
            player=world.try_spawn_actor(bp,tf)
            if player:break
        if not player:raise RuntimeError('No unblocked vehicle spawn point')
        reverse=False
        while True:
            for event in pygame.event.get():
                if event.type==pygame.QUIT or (event.type==pygame.KEYDOWN and event.key==pygame.K_ESCAPE):return
                if event.type==pygame.KEYDOWN and event.key==pygame.K_q:reverse=not reverse
            keys=pygame.key.get_pressed()
            control=carla.VehicleControl(throttle=.5 if keys[pygame.K_w] else 0,
                    brake=1 if keys[pygame.K_s] else 0,steer=.45*(int(keys[pygame.K_d])-int(keys[pygame.K_a])),
                    hand_brake=bool(keys[pygame.K_SPACE]),reverse=reverse)
            player.apply_control(control)
            tf=player.get_transform();f=tf.get_forward_vector();v=player.get_velocity()
            world.get_spectator().set_transform(carla.Transform(carla.Location(tf.location.x-8*f.x,tf.location.y-8*f.y,tf.location.z+4),
                                                  carla.Rotation(pitch=-15,yaw=tf.rotation.yaw)))
            window.fill((9,19,33))
            for y,text in enumerate(['Click this window for keys; view the road in CARLA.',
                                    'W/S: throttle/brake · A/D: steer · Q: reverse · Esc: quit',
                                    f'Speed: {(v.x*v.x+v.y*v.y+v.z*v.z)**.5*3.6:.1f} km/h']):
                window.blit(font.render(text,True,(220,235,245)),(18,20+y*38))
            pygame.display.flip();clock.tick(20)
    finally:
        if player:
            try:player.destroy()
            except Exception:pass
        pygame.quit()


if __name__=='__main__':
    code=0
    try:run()
    except Exception as exc:print(str(exc),file=sys.stderr);code=1
    sys.stdout.flush();sys.stderr.flush();os._exit(code)
