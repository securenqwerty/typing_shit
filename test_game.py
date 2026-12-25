"""Проверки без окна, звука и записи в файлы игрока."""
import os
import tempfile
import unittest
from unittest.mock import patch

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
import storage
import texts
from config import GameMode, GameState, MODE_ORDER, GROUND_Y, FLOOR_H, HEIGHT
from enemy import Enemy
from mishiak import Game
from words import WordProvider


class GameTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        paths = {key: os.path.join(directory.name, os.path.basename(value))
                 for key, value in vars(storage).items() if key.endswith("_FILE")}
        paths["BASE_DIR"] = directory.name
        for mock in (patch.multiple(storage, **paths), patch("mishiak.SoundManager"),
                     patch("storage.setup_logging")):
            mock.start()
            self.addCleanup(mock.stop)
        self.game = Game()
        self.addCleanup(pygame.quit)

    def frame(self, *events):
        g = self.game
        g.click = False
        for event in events:
            pygame.event.post(event)
        g.handle_events()
        g.update(.016)
        g.draw()
        g.menu.update(.5)
        g.draw()

    def click(self, x, y):
        self.frame(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=(x,y)))

    def key(self, key):
        self.frame(pygame.event.Event(pygame.KEYDOWN, key=key, unicode=""))

    def test_fractional_blur(self):
        from optics import defocus
        page = pygame.Surface((640, 400))
        pygame.draw.line(page, "white", (320,0), (320,399))
        values = []
        for radius in (0, .08, .55, 1.29, 1.31, 2):
            result = defocus(page, radius)
            self.assertEqual(result.get_size(), page.get_size())
            values.append(result.get_at((320,192)).g)
            self.assertEqual(result.get_at((320,191)), result.get_at((320,192)))
        self.assertLessEqual(values[0]-values[1], 6)
        self.assertLessEqual(abs(values[3]-values[4]), 5)
        self.assertEqual(values, sorted(values, reverse=True))
        self.assertGreater(len(set(values)), 3)

    def test_perspective_click_and_reverse(self):
        g = self.game
        g.menu.update(1)
        g.view.update(1, (780,20), False)
        g.draw()
        x,y,w = g.view.matrix @ (701/800,43/600,1)
        point = (round(g.viewport.x+g.viewport.w*x/w), round(g.viewport.y+g.viewport.h*y/w))
        g.mouse_pos = g.canvas_pos(point)
        self.assertLessEqual(pygame.Vector2(g.mouse_pos).distance_to((701,43)), 1.5)
        g.click = True
        g.draw()
        self.assertEqual(g.state, GameState.SETTINGS)
        g.menu.update(.22)
        g.draw()
        pose = g.menu.title_pose()
        self.assertTrue(400 < pose[0].x < 701)
        g.change_state(GameState.MENU)
        self.assertEqual(g.menu.title_pose(), pose)
        g.menu.update(.1)
        self.assertLess(g.menu.return_progress(500,500), g.menu.return_progress(50,500))
        self.assertGreater(g.menu.title_pose()[0].x, pose[0].x)
        g.menu.update(.5)
        self.assertIsNone(g.menu.heading)
        self.assertFalse(g.menu.departing)

    def test_navigation(self):
        g = self.game
        self.assertTrue(g.settings["fullscreen"])
        self.key(pygame.K_F11)
        self.click(145, 300)
        self.assertTrue(g.menu.open)
        self.frame(pygame.event.Event(pygame.MOUSEWHEEL, y=1))
        self.assertEqual(g.selected_difficulty, "easy")
        self.click(400, 40)
        self.assertIsNone(g.menu.picker)
        self.click(655, 300)
        self.click(655, 368)
        self.assertEqual(g.selected_mode, MODE_ORDER[1])
        self.click(700, 42)
        self.click(280, 540)
        self.assertEqual(g.state, GameState.CONTROLS)
        self.key(pygame.K_ESCAPE)
        self.assertEqual(g.state, GameState.SETTINGS)
        self.click(530, 348)
        self.assertTrue(storage.load_settings()["fullscreen"])
        self.assertEqual(g.canvas_pos(g.viewport.center), (400,300))
        self.key(pygame.K_F11)
        self.assertFalse(storage.load_settings()["fullscreen"])
        self.key(pygame.K_ESCAPE)
        self.click(210, 550)
        self.click(280, 540)
        self.assertEqual(g.state, GameState.STATISTICS)
        self.click(520, 525)
        self.assertEqual(g.state, GameState.LEADERBOARD)
        self.key(pygame.K_ESCAPE)
        self.click(400, 300)
        self.assertEqual(g.state, GameState.PLAYING)
        self.key(pygame.K_ESCAPE)
        self.click(400, 307)
        self.assertTrue(g.has_save)
        self.click(400, 370)
        self.assertEqual(g.state, GameState.PAUSED)

    def test_fps_controls(self):
        g = self.game
        self.key(pygame.K_F11)
        self.click(701,43)
        self.assertEqual(g.settings["fps_limit"],60)
        self.click(624,298)
        self.assertEqual(storage.load_settings()["fps_limit"],75)
        self.click(534,378)
        self.assertTrue(storage.load_settings()["show_fps"])
        g.change_setting("fps_limit",360)
        self.click(624,298)
        self.assertEqual(storage.load_settings()["fps_limit"],0)
        self.click(444,298)
        self.assertEqual(storage.load_settings()["fps_limit"],360)
        storage.save_settings({"fps_limit": -5, "show_fps": "false"})
        self.assertEqual(storage.load_settings()["fps_limit"],60)
        self.assertFalse(storage.load_settings()["show_fps"])

    def test_cascade_on_other_pages(self):
        g = self.game
        for page in (GameState.LEADERBOARD, GameState.ACHIEVEMENTS, GameState.CONTROLS,
                     GameState.STATISTICS, GameState.UPGRADES, GameState.CAMPAIGN,
                     GameState.PAUSED, GameState.GAMEOVER):
            g.menu.anchor = (400,556)
            g.change_state(page)
            g.menu.update(.24)
            g.draw()
            partial = len(g.menu.elements)
            g.menu.update(.7)
            g.draw()
            self.assertLess(partial,len(g.menu.elements), page)

    def test_fullscreen_restart(self):
        self.key(pygame.K_F11)
        self.assertFalse(storage.load_settings()["fullscreen"])
        restarted = Game()
        self.assertTrue(restarted.settings["fullscreen"])
        self.assertTrue(restarted.screen.get_flags() & pygame.FULLSCREEN)

    def test_native_menu_and_depth(self):
        from ui import raster_text
        g = self.game
        self.assertEqual(g.canvas.get_size(), g.viewport.size)
        original = raster_text("Играть", g.menu.play, (255,255,255), 1)
        large = raster_text("Играть", g.menu.play, (255,255,255), 2)
        self.assertGreater(large.get_width(), 1.9 * original.get_width())
        near = min(g.rain.drops, key=lambda d: d.z)
        far = max(g.rain.drops, key=lambda d: d.z)
        self.assertGreater(near.sprite.get_height(), far.sprite.get_height())
        self.assertGreater(near.speed/near.z, far.speed/far.z)
        g.update(.016)
        g.draw()
        self.assertNotEqual(g.view.orbit, pygame.Vector2())
        self.key(pygame.K_F11)
        self.assertEqual(g.canvas.get_size(), (800, 600))
        self.assertEqual(g.rain.size, g.screen.get_size())

    def test_blur(self):
        from menu import defocus
        layer = pygame.Surface((100, 100))
        layer.fill("black")
        pygame.draw.line(layer, "white", (50, 0), (50, 99))
        blurred = defocus(layer, 5)
        self.assertGreater(blurred.get_at((48, 50)).r, 0)
        self.assertLess(blurred.get_at((50, 50)).r, 255)
        self.assertIs(defocus(layer, 0), layer)
        g = self.game
        g.menu.toggle("difficulty")
        g.menu.update(.13)
        g.draw()
        self.assertTrue(0 < g.menu.focus < 1)
        g.menu.update(.4)
        self.assertEqual(g.menu.focus, 1)
        g.menu.toggle()
        for _ in range(30):
            g.menu.update(1/60)
            g.draw()
        self.assertEqual(g.menu.focus, 0)
        self.assertIsNone(g.menu.picker)

    def unique(self):
        initials = [e.word[0].casefold() for e in self.game.enemies]
        self.assertEqual(len(initials), len(set(initials)))

    def test_spawns(self):
        g = self.game
        for language in ("ru", "en"):
            texts.set_lang(language)
            for mode in MODE_ORDER:
                g.reset_session(mode, "hard", False)
                g.rng.seed(13)
                for i in range(35):
                    g.spawn_enemy()
                    g.spawn_bonus()
                    self.unique()
                g.restore_enemies(Enemy.from_dict(e.to_dict()) for e in g.enemies)
                self.unique()

    def test_phases(self):
        g = self.game
        g.start_game(GameMode.CLASSIC, "hard", True)
        shield = Enemy("дом", 1, kind="shield")
        shield.set_shield("код")
        g.enemies.append(shield)
        g.spawn_boss()
        boss = g.enemies[-1]
        self.assertEqual(boss.kind, "boss")
        for _ in range(20):
            g.spawn_enemy()
        g.complete_word(0, shield)
        self.unique()
        while boss.lives > 1:
            g.complete_word(0, boss)
            self.unique()
        g.update_playing(10)
        self.unique()

    def test_exhaustion_and_legacy(self):
        g = self.game
        g.words = WordProvider("ru")
        g.words.banks = {b: ["кот", "кит"] for b in g.words.banks}
        g.restore_enemies([Enemy("кот", 1), Enemy("кит", 1)])
        for _ in range(15):
            g.spawn_enemy()
        self.assertEqual(len(g.enemies), 1)
        legacy = {"name": "A", "avatar": 4, "coins": 7, "history": [{"name": "A", "score": 83}]}
        storage.save_json(os.path.join(storage.BASE_DIR, "profile.json"), legacy)
        result = storage.load_progress()
        self.assertEqual(result["coins"], 7)
        self.assertEqual(result["history"], [{"score": 83}])
        self.assertNotIn("avatar", result)
        self.assertNotIn("name", result)
    def test_prefix_switch(self):
        g = self.game
        g.start_game(GameMode.CLASSIC, "medium", False)
        first,second = Enemy("лампа",1), Enemy("башня",1)
        g.enemies = [first,second]
        for char in "лаб":
            g.handle_char(char)
        self.assertIs(g.targets[0],second)
        g.update(.95)
        g.handle_char("а")
        self.assertEqual(second.typed_text,"ба")
        self.assertEqual(first.typed_text,"")
        self.assertEqual(g.total_score,2)
        self.assertFalse(g.mistakes)
        g.handle_char("ц")
        self.assertIs(g.targets[0],second)
        self.assertEqual(g.mistakes,{"ш":1})
        g.backspace(0)
        self.assertEqual(g.input_tail[0],"б")
        g.release_target(0)
        self.assertEqual(g.input_tail[0],"")

    def test_repeated_attempts_and_complete_words(self):
        g = self.game
        for attempt in ("вода","ввода","вовода","водвода","во"*20+"вода","лавовода","вощвода"):
            with self.subTest(attempt=attempt):
                g.start_game(GameMode.CLASSIC,"medium",False)
                other = Enemy("лампа",1)
                g.enemies = [Enemy("вода",1),other]
                for char in attempt:
                    g.handle_char(char)
                self.assertEqual(g.enemies,[other])
                self.assertEqual(g.kills,1)
                self.assertEqual(g.productive_chars,4)
                self.assertEqual(g.total_keystrokes,len(attempt))
                self.assertIsNone(g.targets[0])
                if attempt == "вода":
                    score = g.total_score
                self.assertEqual(g.total_score,score)

    def test_overlapping_prefix_and_coop(self):
        g = self.game
        g.start_game(GameMode.CLASSIC,"medium",False)
        a,b,c = Enemy("заводской",1,owner=0),Enemy("вода",1,owner=0),Enemy("лёд",1,owner=1)
        g.enemies = [a,b,c]
        g.type_char(1,"л")
        for letter in "завода":
            g.type_char(0,letter)
        self.assertNotIn(b,g.enemies)
        self.assertEqual(a.typed_text,"")
        self.assertEqual(c.typed_text,"л")
        self.assertEqual(g.total_keystrokes,7)
        self.assertIs(g.targets[1],c)

    def test_wide_field_and_flat_words(self):
        g = self.game
        g.start_game(GameMode.CLASSIC,"medium",False)
        g.menu.update(1)
        screen = pygame.Surface((1920,1080))
        g.draw_hud(screen)
        self.assertTrue(screen.subsurface((0,0,160,100)).get_bounding_rect())
        self.assertTrue(screen.subsurface((1760,0,160,100)).get_bounding_rect())
        self.assertTrue(screen.subsurface((850,0,220,100)).get_bounding_rect())
        for x in (10,700):
            e = Enemy("факт",1)
            e.x,e.y=x,200
            screen.fill(0)
            g.camera.word(screen,e,False)
            box=screen.get_bounding_rect()
            if x == 10:
                self.assertLess(box.left,55)
                size=box.size
            else:
                self.assertGreater(box.right,1800)
                self.assertEqual(box.size,size)

    def test_results_follow_pointer(self):
        g = self.game
        g.start_game(GameMode.CLASSIC,"medium",False)
        g.end_game()
        g.update(3)
        g.mouse_pos = (30,60)
        g.update(.6)
        left = g.view.yaw
        frozen = g.rain.time
        g.mouse_pos = (770,540)
        g.update(.6)
        g.draw()
        self.assertGreater(left,0)
        self.assertLess(g.view.yaw,0)
        self.assertEqual(g.rain.time,frozen)
        x,y,_ = g.view.project(227,529)
        p = g.viewport
        mouse = (p.left+x*p.width/800, p.top+y*p.height/600)
        self.assertEqual(g.canvas_pos(mouse),(227,529))

    def test_slow_typing_and_transparent_words(self):
        g = self.game
        g.start_game(GameMode.CLASSIC, "medium", False)
        e = Enemy("море", 1)
        e.x,e.y = 300,210
        g.enemies.append(e)
        g.handle_char("м")
        g.update(.1)
        self.assertAlmostEqual(e.y,213)
        self.assertAlmostEqual(g.play_time,.05)
        self.assertAlmostEqual(g.real_time,.1)
        self.assertGreater(g.camera.zoom,1.06)
        surface = pygame.Surface((800,600))
        surface.fill((67,)*3)
        g.camera.word(surface,e,False)
        self.assertGreaterEqual(pygame.surfarray.array3d(surface).min(),67)
        g.release_target(0)
        g.update(.1)
        self.assertAlmostEqual(e.y,219)

    def test_enter_and_skip_rewind(self):
        g = self.game
        g.start_game(GameMode.ACCURACY,"medium",False)
        g.enemy_escaped(Enemy("берег",1))
        self.assertEqual(g.floor.stack()[0][0],"берег")
        self.assertFalse(g.floor.hits)
        g.end_game()
        self.key(pygame.K_SPACE)
        self.assertEqual(g.state,GameState.GAMEOVER)
        self.key(pygame.K_RETURN)
        self.assertTrue(g.floor.rewinding)
        self.key(pygame.K_SPACE)
        self.assertEqual(g.state,GameState.PLAYING)
        self.assertFalse(g.floor.stack())

    def test_final_impact_speed_and_freeze(self):
        from config import CONFIG
        from scene import FALL_TIME, MENU_APPROACH
        g = self.game
        g.start_game(GameMode.CLASSIC, "medium", False)
        g.health = 1
        g.slow_timer = 4
        target = Enemy("море",1)
        target.y = 200
        slow,fast = Enemy("снег",1), Enemy("ветер",3)
        for e in (slow,fast):
            e.y = g.floor.landing(e)-e.text_size()[1]-.05
        g.enemies = [target,slow,fast]
        g.handle_char("м")
        g.update(.05)
        self.assertEqual(g.state,GameState.COLLAPSE)
        self.assertEqual(g.floor.hits[-1][1],"ветер")
        v = 3*60*.5*CONFIG["slow"]["factor"]
        self.assertAlmostEqual(g.floor.impact_speed,v)
        g.floor.time = 1e-6
        self.assertGreater(g.floor.beam(400,0,-1)[0],400)
        self.assertAlmostEqual((g.floor.beam(400,0,1)[1]-GROUND_Y)/1e-6,v,delta=.005)
        g.floor.time = MENU_APPROACH
        steps = []
        for _ in range(10):
            previous = g.floor.world_time
            g.update((FALL_TIME-MENU_APPROACH)/10)
            steps.append(g.floor.world_time-previous)
        self.assertEqual(steps,sorted(steps, reverse=True))
        g.update(.01)
        self.assertEqual(g.state,GameState.GAMEOVER)
        snapshot = (g.rain.time, g.rain.drops[0].y, g.floor.travel)
        g.mouse_pos = (227,529)
        g.update(.25)
        g.draw()
        self.assertEqual(snapshot,(g.rain.time,g.rain.drops[0].y,g.floor.travel))
        self.assertGreater(g.menu.hover[(227,529)],0)

    def test_floor_width_and_word_focus(self):
        g = self.game
        g.start_game(GameMode.CLASSIC,"medium",False)
        for x in (45,630):
            e = Enemy("волна",1)
            e.x,e.y = x,180
            g.targets[0] = None
            g.camera.update(g,2)
            start = e.center()
            g.targets[0] = e
            g.camera.update(g,2)
            self.assertEqual(g.camera.project(e)[:2], start)
            self.assertGreater(g.camera.zoom,1.15)
            self.assertEqual(e.center(),start)
            screen = pygame.Surface((1920,1080))
            g.floor.draw_base(screen,g.view,pygame.Rect(240,0,1440,1080),(0,0))
            for px in (0,959,1919):
                self.assertGreater(screen.get_at((px,1078)).r,0)

    def test_focus_uses_one_world_transform(self):
        g = self.game
        g.start_game(GameMode.CLASSIC,"medium",False)
        left,right,middle = [Enemy(w,1) for w in ("река","вода","дом")]
        for e,x,y in zip((left,right,middle),(20,660,360),(180,340,245)):
            e.x,e.y = x,y
            g.enemies.append(e)
        for target in (left,right):
            g.handle_char(target.word[0])
            self.assertIs(g.targets[0],target)
            for _ in range(8):
                g.update(.025)
                x,y,k = g.camera.project(target)
                for other in (left,right,middle):
                    ox,oy,scale = g.camera.project(other)
                    self.assertEqual(scale,k)
                    self.assertAlmostEqual(ox-x,(other.center()[0]-target.center()[0])*k)
                    self.assertAlmostEqual(oy-y,(other.center()[1]-target.center()[1])*k)
                if target is left:
                    self.assertEqual((x,y),target.center())
            self.assertGreater(k,1.)
            g.release_target(0)
        g.camera.update(g,2)
        for e in (left,right,middle):
            self.assertEqual(g.camera.project(e)[:2],e.center())

    def test_zoom_survives_impact_in_world_coordinates(self):
        from scene import FALL_TIME
        g = self.game
        g.start_game(GameMode.CLASSIC,"medium",False)
        target,other = Enemy("река",1), Enemy("дом",1)
        target.x,target.y = 118,240
        other.x,other.y = 510,375
        g.enemies.extend((target,other))
        g.handle_char("р")
        g.update(.25)
        start = g.camera.zoom
        g.end_game()
        self.assertEqual(g.floor.words[1][1:3],other.center())
        g.update(.1)
        self.assertTrue(1 < g.camera.zoom < start)
        frame = g.camera.project(other)
        g.update(FALL_TIME)
        g.restart()
        g.update(FALL_TIME-.1)
        for a,b in zip(frame,g.camera.project(other)):
            self.assertAlmostEqual(a,b)

    def test_shared_projection_after_break(self):
        from scene import FALL_TIME
        g = self.game
        g.start_game(GameMode.CLASSIC, "medium", False)
        g.floor.hit(135, "берег")
        g.end_game()
        frame = pygame.Rect(0,0,1920,1080)
        menu = pygame.Rect(240,0,1440,1080)
        flat = g.view.on_screen(menu,frame,0)
        self.assertEqual(flat.unproject(frame, (960,540)), (400,300))
        poses = []
        for focus in ((0,0),(800,600)):
            g.mouse_pos = focus
            g.update(.52)
            page = g.view.on_screen(menu,frame,1)
            poses.append(page.matrix.copy())
            for x,y in ((-112,380),(227,529),(712,185),(915,420)):
                u,v,_ = g.view.project(x,y)
                point = menu.x + u*1.8, menu.y + v*1.8
                self.assertEqual(page.unproject(frame, point), (round(100+x*.75),y))
        self.assertGreater(abs(poses[0]-poses[1]).max(),.1)
        g.update(FALL_TIME)
        g.mouse_pos = (0,300)
        g.update(.4)
        g.restart()
        g.update(FALL_TIME-.52)
        replay = g.view.on_screen(menu,frame,1)
        self.assertLess(abs(replay.matrix-poses[0]).max(),1e-8)

    def test_pile_and_rewind(self):
        from scene import FALL_TIME, REPAIR_TIME
        g = self.game
        g.start_game(GameMode.CLASSIC, "medium", False)
        g.menu.update(1)
        g.view.update(1,(211,164),True,1.12)
        for x,w in ((100,"луна"),(100,"дождь"),(600,"утро")):
            g.floor.hit(x,w)
        a,b,c = g.floor.stack()
        self.assertLess(b[2],a[2])
        self.assertEqual(a[2],c[2])
        g.end_game()
        floor=g.floor
        games = g.progress["stats"]["games"]
        self.assertEqual(len(floor.pieces),2)
        g.update(.70)
        sample = pygame.Surface((800,600))
        floor.draw_fall(sample)
        pose = g.view.matrix.copy()
        travel = floor.travel
        g.update(FALL_TIME)
        g.draw()
        self.assertEqual(g.state,GameState.GAMEOVER)
        g.mouse_pos = (227,529)
        g.click = True
        g.draw()
        self.assertTrue(floor.rewinding)
        g.update(FALL_TIME-.70)
        replay = pygame.Surface((800,600))
        floor.draw_fall(replay)
        self.assertEqual(pygame.image.tobytes(sample,"RGB"),pygame.image.tobytes(replay,"RGB"))
        self.assertAlmostEqual(floor.travel, travel)
        self.assertLess(abs(g.view.matrix-pose).max(),1e-8)
        g.update(.71+REPAIR_TIME)
        self.assertEqual(g.state,GameState.PLAYING)
        self.assertFalse(g.floor.hits)
        self.assertEqual(g.health,g.max_health)
        self.assertEqual(g.progress["stats"]["games"],games)

    def test_ink_contacts_at_different_aspects(self):
        from scene import Floor
        g = self.game
        g.start_game(GameMode.CLASSIC,"medium",False)
        for dimensions in ((800,600),(1920,1080)):
            f = g.floor = Floor(dimensions)
            e = Enemy("река",1)
            e.x = 280
            e.y = f.landing(e)-e.text_size()[1]
            self.assertGreater(e.y+e.text_size()[1],GROUND_Y)
            screen = pygame.Surface(dimensions,pygame.SRCALPHA)
            g.camera.word(screen,e,False)
            base = GROUND_Y*dimensions[1]/HEIGHT
            self.assertAlmostEqual(screen.get_bounding_rect().bottom,base,delta=2)
            f.hit(e.center()[0],e.word,100)
            screen.fill(0)
            f.draw(screen,g)
            lower = screen.get_bounding_rect()
            self.assertAlmostEqual(lower.bottom,base,delta=2)
            e.y = f.landing(e)-e.text_size()[1]
            screen.fill(0)
            g.camera.word(screen,e,False)
            self.assertAlmostEqual(screen.get_bounding_rect().bottom,lower.top,delta=2)
            e.x += 42
            if dimensions[0]==1920:
                self.assertGreater(f.landing(e),GROUND_Y)

    def test_overhang_rotates_and_saves(self):
        g = self.game
        g.start_game(GameMode.CLASSIC,"medium",False)
        f = g.floor
        f.hit(310,"вода",120)
        f.update(.5)
        f.hit(310+round(52/f.sx),"память",120)
        f.update(.15)
        self.assertGreater(f.bodies[1].angle,.1)
        original = f.snapshot()
        g.save_game()
        g.load_game()
        for actual,expected in zip(g.floor.snapshot(),original):
            for a,b in zip(actual,expected):
                self.assertAlmostEqual(a,b)
        for floor in (f,g.floor):
            floor.update(.9)
            upper = floor.bodies[1]
            self.assertAlmostEqual(max(c.y for c in upper.corners),GROUND_Y*floor.sy,delta=1)
            self.assertGreater(upper.angle,.2)
            self.assertLess(upper.v.length(),2)

    def test_cracks_save_and_collapse(self):
        g = self.game
        g.start_game(GameMode.CLASSIC, "medium", False)
        e = Enemy("луна", 1)
        g.enemies.append(e)
        g.enemy_escaped(e)
        self.assertEqual(g.floor.hits[-1][1], "луна")
        g.save_game()
        g.load_game()
        self.assertEqual(g.floor.hits[-1][1], "луна")
        self.key(pygame.K_ESCAPE)
        g.health = 1
        e = Enemy("река",1)
        e.y = g.floor.landing(e)-e.text_size()[1]-.5
        g.enemies = [e, Enemy("мир",1)]
        g.update(.016)
        self.assertEqual(g.state,GameState.COLLAPSE)
        self.assertTrue(g.floor.pieces)
        self.assertTrue(g.floor.words)
        games = g.progress["stats"]["games"]
        for _ in range(44):
            g.update(.05)
            g.draw()
        self.assertEqual(g.state,GameState.GAMEOVER)
        self.assertEqual(games,g.progress["stats"]["games"])
        g.mouse_pos = (400,529)
        g.draw()
        self.assertIsNone(g.tooltip)
        self.assertFalse(g.has_save)

    def test_shared_projection(self):
        g = self.game
        g.start_game(GameMode.CLASSIC, "medium", False)
        self.assertEqual(GROUND_Y+FLOOR_H, HEIGHT)
        e = Enemy("слово", 1)
        e.x = 580
        e.y = GROUND_Y - e.text_size()[1]
        g.enemies.append(e)
        for focus in ((0,0), (800,300), (800,600), (400,300)):
            g.view.update(2, focus, True, 1.06)
            for x in (0,800):
                self.assertAlmostEqual(g.view.project(x, HEIGHT)[1], HEIGHT)
                for y in (0,600):
                    u,v,_ = g.view.project(x,y)
                    self.assertTrue(-.001 <= u <= 800.001)
                    self.assertTrue(-.001 <= v <= 600.001)
            x,y,size = g.camera.project(e)
            self.assertAlmostEqual(size, 1.)
            self.assertAlmostEqual(y+e.text_size()[1]/2, GROUND_Y)
            # Буква на глубине пола попадает в ту же точку, что и сам пол.
            u,v,w = g.view.matrix @ (x/800, GROUND_Y/600, 1.)
            pos = g.view.project(x, GROUND_Y, 1.)
            self.assertAlmostEqual(pos[0], 800*u/w)
            self.assertAlmostEqual(pos[1], 600*v/w)
        g.enemy_escaped(e)
        self.assertEqual(g.floor.hits[-1][0], round(x))

    def test_focus_and_modes(self):
        g = self.game
        for mode in (GameMode.ACCURACY, GameMode.ENDLESS):
            g.start_game(mode, "medium", False)
            g.enemy_escaped(Enemy("море",1))
            self.assertFalse(g.floor.hits)
            self.assertEqual(g.health,g.max_health)
        g.start_game(GameMode.CLASSIC,"medium",False)
        e = Enemy("море",1)
        e.y = 180
        g.enemies.append(e)
        g.handle_char("м")
        g.update(.05)
        g.draw()
        zoom = g.camera.zoom
        self.assertGreater(zoom,1)
        g.release_target(0)
        g.update(.05)
        self.assertLess(g.camera.zoom,zoom)
        g.end_game(victory=True)
        self.assertEqual(g.state,GameState.GAMEOVER)

    def test_effect_bank(self):
        from sound import SoundManager
        load = SoundManager._load_file
        with patch.object(SoundManager, "_load_file", autospec=True,
                          side_effect=lambda bank, key: None if key == "music" else load(bank, key)):
            bank = SoundManager()
        self.assertTrue(bank.enabled)
        self.assertEqual(set(bank.sounds), set(bank.SOUND_NAMES))
        for name in ("click", "click2", "click3", "ui", "back", "scroll"):
            self.assertLess(bank.sounds[name].get_length(), .3)
        bank.set_volumes(0, 0)
        bank.play("click")
        self.assertEqual(bank.key_index, 0)

    def test_full_return_cascade(self):
        from menu import ease_out_cubic
        self.assertEqual(ease_out_cubic(.5), .875)
        g = self.game
        g.menu.anchor = (701,43)
        g.change_state(GameState.SETTINGS)
        g.menu.update(1)
        g.draw()
        g.change_state(GameState.MENU)
        returning = [e[1] for e in g.menu.departing]
        self.assertIn(texts.t("set_music"), returning)
        self.assertIn(texts.t("back"), returning)
        self.assertIn(texts.t("controls"), returning)
        self.assertEqual(returning.count("+"), 3)
        self.assertEqual(sum(t.endswith("%") for t in returning), 2)
        g.menu.update(.175)
        self.assertAlmostEqual(g.menu.return_progress(0,500), .875)
        g.menu.update(.36)
        self.assertTrue(all(g.menu.return_progress(e[-1],800) == 1 for e in g.menu.departing))

    def test_button_cascade(self):
        g = self.game
        g.update(.13)
        g.draw()
        left, play, right = [g.menu.entrance((x,300), g)[1] for x in (145,400,655)]
        self.assertGreater(play, left)
        self.assertEqual(left, right)
        self.assertEqual(right, 0)
        g.menu.update(.6)
        g.draw()
        g.menu.anchor = (701, 43)
        g.change_state(GameState.SETTINGS)
        g.menu.update(.18)
        g.draw()
        self.assertGreater(g.menu.entrance((624,113), g)[1], g.menu.entrance((444,113), g)[1])
        dx, dy = g.menu.displacement((534,113), 0)
        self.assertGreater(dx, 0)
        self.assertLess(dy, 0)
        self.assertGreater(g.menu.entrance((534,113), g)[1], 0)
        self.assertEqual(g.menu.entrance((534,442), g)[1], 0)
        g.menu.update(.6)
        g.draw()
        g.menu.anchor = (520,542)
        g.change_state(GameState.MENU)
        self.assertTrue(g.menu.departing)
        g.menu.update(.10)
        g.draw()
        self.assertEqual(g.menu.source,(701,43))
        self.assertEqual(g.menu.entrance((400,300),g)[1], 0)
        g.menu.update(.65)
        g.draw()
        self.assertFalse(g.menu.departing)
        self.assertEqual(g.menu.entrance((588,556), g), (1.,1.))

    def test_picker_reverse_midway(self):
        g = self.game
        g.menu.update(.7)
        g.menu.toggle("mode")
        g.menu.update(.12)
        g.draw()
        g.menu.toggle()
        g.menu.update(.02)
        self.assertAlmostEqual(g.menu.cascade, .10)
        g.draw()
        g.menu.update(.5)
        self.assertIsNone(g.menu.picker)


    def test_cascade_changes_direction_with_source(self):
        g = self.game
        g.menu.update(1)
        g.draw()
        for source,near,far in [((40,300),(100,300),(700,300)),
                                ((760,300),(700,300),(100,300)),
                                ((400,560),(400,510),(400,80))]:
            g.menu.anchor = source
            g.change_state(GameState.CAMPAIGN)
            g.menu.update(.15)
            g.draw()
            self.assertGreater(g.menu.entrance(near,g)[1],0)
            self.assertEqual(g.menu.entrance(far,g)[1],0)
            self.assertEqual(g.menu.displacement(near,1), (0,0))
            self.assertLess(g.menu.delay(near), g.menu.delay(far))

    def test_upgrades_armor_and_cost_scaling(self):
        from config import UPGRADES, CONFIG
        g = self.game
        # Броня даёт +20 HP за уровень
        g.progress["upgrades"]["max_hp"] = 3
        g.start_game(GameMode.CLASSIC, "medium", False)
        self.assertEqual(g.max_health, CONFIG["max_health"] + 60)
        self.assertEqual(g.health, CONFIG["max_health"] + 60)
        # Для всех улучшений цена растёт на 50% с каждым уровнем
        for uid, cfg in UPGRADES.items():
            g.progress["upgrades"][uid] = 0
            self.assertEqual(g.upgrade_cost(uid), cfg["cost"])
            g.progress["upgrades"][uid] = 1
            self.assertEqual(g.upgrade_cost(uid), int(cfg["cost"] * 1.5 + 0.5))
            g.progress["upgrades"][uid] = 2
            self.assertEqual(g.upgrade_cost(uid), int(cfg["cost"] * 2.25 + 0.5))

    def test_themes_and_custom_background(self):
        g = self.game
        g.change_state(GameState.THEMES)
        g.draw()
        self.assertIsNone(g.bg_surface)  # classic theme
        g.change_setting("theme", "midnight")
        self.assertIsNotNone(g.bg_surface)
        self.assertEqual(storage.load_settings()["theme"], "midnight")
        # Проверяем загрузку кастомного фона
        with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as tmp:
            tmp_path = tmp.name
        try:
            img = pygame.Surface((64, 64))
            img.fill((120, 40, 200))
            pygame.image.save(img, tmp_path)
            g.change_setting("custom_bg", tmp_path)
            self.assertIsNotNone(g.bg_surface)
            self.assertEqual(storage.load_settings()["custom_bg"], tmp_path)
            g.draw()
            # Сбрасываем фон и возвращаемся к теме classic
            g.change_setting("custom_bg", "")
            g.change_setting("theme", "classic")
            self.assertIsNone(g.bg_surface)
        finally:
            if os.path.exists(tmp_path):
                os.remove(tmp_path)

    def test_vertical_camera_pan(self):
        g = self.game
        self.assertEqual(g.camera_pan, 0.0)
        self.assertFalse(g.pan_active)
        # Старт игры кликом по кнопке «Играть»: меню не должно раздваиваться (menu.previous is None)
        g.menu.update(1.0)
        g.draw()
        g.mouse_pos = (400, 300)
        g.click = True
        g.draw()
        self.assertEqual(g.state, GameState.PLAYING)
        self.assertTrue(g.pan_active)
        self.assertIsNone(g.menu.previous)
        self.assertIsNotNone(g.pan_menu_snapshot)
        self.assertEqual(g.pan_to, 1.0)
        g.update(g.pan_duration * 0.5)
        self.assertTrue(0.0 < g.camera_pan < 1.0)
        g.draw()
        g.update(g.pan_duration)
        self.assertFalse(g.pan_active)
        self.assertEqual(g.camera_pan, 1.0)
        # Выход в главное меню: камера поднимается вверх (1.0 -> 0.0)
        g.change_state(GameState.MENU)
        self.assertTrue(g.pan_active)
        self.assertEqual(g.pan_to, 0.0)
        g.update(g.pan_duration * 0.5)
        self.assertTrue(0.0 < g.camera_pan < 1.0)
        g.draw()
        g.update(g.pan_duration)
        self.assertFalse(g.pan_active)
        self.assertEqual(g.camera_pan, 0.0)

    def test_rain_depth_layers_and_transparent_cracks(self):
        g = self.game
        # Проверяем разделение букв фона на дальний (z >= 1) и ближний (z < 1) слои
        near = [d for d in g.rain.drops if d.z < 1.0]
        far = [d for d in g.rain.drops if d.z >= 1.0]
        self.assertTrue(near and far)
        back_buf = pygame.Surface(g.screen.get_size())
        front_buf = pygame.Surface(g.screen.get_size())
        g.rain.draw(back_buf, g.view, (0, 0), layer="back")
        g.rain.draw(front_buf, g.view, (0, 0), layer="front")
        # Проверяем, что трещины на полу прозрачные (сквозь них виден цвет фона, а не чёрный)
        g.start_game(GameMode.CLASSIC, "medium", False)
        g.floor.hit(400, "трещина")
        g.health = 50
        g.floor.damage = 0.5
        test_screen = pygame.Surface((800, 600))
        bg_color = (20, 90, 140)
        test_screen.fill(bg_color)
        g.floor.draw_base(test_screen, g.view, pygame.Rect(0, 0, 800, 600), (0, 0))
        found_transparent_crack = False
        for y in range(GROUND_Y + 1, 600):
            for x in range(360, 440):
                if test_screen.get_at((x, y))[:3] == bg_color:
                    found_transparent_crack = True
                    break
            if found_transparent_crack:
                break
        self.assertTrue(found_transparent_crack)
        # Проверяем, что в описаниях улучшений нет текста "+50%"
        for lang in ("ru", "en", "kk"):
            for key, val in texts.TEXTS[lang].items():
                if key.startswith("upg_") and key.endswith("_desc"):
                    self.assertNotIn("+50%", val)

    def test_datasets_kazakh_and_difficulty_max_len(self):
        from config import CONFIG, dataset_file
        for lang in ("ru", "en", "kk"):
            self.assertTrue(os.path.isfile(dataset_file(lang)))
            provider = WordProvider(lang, "builtin")
            total = sum(len(v) for v in provider.banks.values())
            self.assertEqual(total, 10000)
            for diff, max_len in (("easy", 5), ("medium", 8), ("hard", 15)):
                self.assertEqual(CONFIG["difficulty"][diff]["max_word_len"], max_len)
                for bank in ("easy", "medium", "hard"):
                    for _ in range(15):
                        w = provider.choose(bank, set(), max_len=max_len)
                        self.assertIsNotNone(w)
                        self.assertLessEqual(len(w), max_len)
        # Проверяем казахский интерфейс и сохранение языка в настройках
        g = self.game
        g.change_setting("language", "kk")
        self.assertEqual(storage.load_settings()["language"], "kk")
        self.assertEqual(texts.LANG, "kk")
        self.assertEqual(texts.t("menu_play"), "Ойнау")
        g.change_state(GameState.SETTINGS)
        g.draw()

    def test_modes_records_bonuses_persistence_and_camera_parallax(self):
        from config import RECORD_MODES
        from words import BONUS_WORDS
        # 1. Оставлены только нужные режимы
        self.assertEqual(
            [m.value for m in MODE_ORDER],
            ["classic", "accuracy", "endless", "blind", "hardcore", "campaign"],
        )
        self.assertNotIn(GameMode.ENDLESS, RECORD_MODES)
        self.assertNotIn(GameMode.CAMPAIGN, RECORD_MODES)
        # 2. ENDLESS не даёт монет и не пишет рекорды
        g = self.game
        g.start_game(GameMode.ENDLESS, "medium", False)
        g.scores = [500]
        before_coins = g.progress["coins"]
        before_records = len(g.records)
        g.end_game()
        self.assertEqual(g.progress["coins"], before_coins)
        self.assertEqual(g.last_stats["coins"], 0)
        self.assertEqual(len(g.records), before_records)
        # 3. CAMPAIGN хранит campaign_best, но не пишет в общую таблицу рекордов
        g.start_game(GameMode.CAMPAIGN, "easy", False, level=1)
        g.scores = [300]
        g.end_game(victory=True)
        self.assertEqual(g.progress["campaign_best"]["1"], 300)
        self.assertEqual(len(g.records), before_records)
        # 4. Бонусные слова отображаются полностью, а вводятся только их спецсимволы
        bonus_sample = Enemy("*ice*", 1.0, is_bonus=True, bonus_type="slow")
        self.assertEqual(bonus_sample.word, "*ice*")
        self.assertEqual(bonus_sample.input_text, "**")
        for bonus_type, words in BONUS_WORDS.items():
            for w in words:
                b = Enemy(w, 1.0, is_bonus=True, bonus_type=bonus_type)
                self.assertEqual(b.input_text, "".join(c for c in w if not c.isalnum()))
                self.assertTrue(len(b.input_text) > 0)
        # Проверяем, что ввод "**" активирует "*ice*"
        g.start_game(GameMode.CLASSIC, "medium", False)
        ice = Enemy("*ice*", 1.0, is_bonus=True, bonus_type="slow")
        g.enemies = [ice]
        g.type_char(0, "*")
        g.type_char(0, "*")
        self.assertNotIn(ice, g.enemies)
        self.assertGreater(g.slow_timer, 0.0)
        # 5. Выбранные режим и сложность сохраняются в settings.json
        g.selected_mode = GameMode.BLIND
        g.selected_difficulty = "hard"
        g.settings["selected_mode"] = "blind"
        g.settings["selected_difficulty"] = "hard"
        storage.save_settings(g.settings)
        loaded = storage.load_settings()
        self.assertEqual(loaded["selected_mode"], "blind")
        self.assertEqual(loaded["selected_difficulty"], "hard")
        # 6. Камера в меню и двигается, и поворачивается в сторону курсора
        g.view.update(2.0, (750, 500), False)
        self.assertNotEqual(g.view.yaw, 0.0)
        self.assertNotEqual(g.view.pitch, 0.0)
        self.assertNotEqual(g.view.matrix[0, 2], 0.0)
        self.assertNotEqual(g.view.matrix[1, 2], 0.0)
