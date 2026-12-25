"""Анимация текстового меню в координатах игрового поля."""
import math
import pygame

from config import WIDTH, HEIGHT, DIFFICULTIES, MODE_ORDER, GameMode, GameState
import storage
from texts import t
from optics import defocus, dissolve, ease_out_cubic
from ui import FONTS, draw_text, wrap_text, pixel_scale, pixels, raster_text

WHITE = (255, 255, 255)
CENTER = WIDTH // 2, HEIGHT // 2
CASCADE_SPEED = 1450.0  # пиксели игрового поля в секунду
SETTLE_TIME = .31
DURATION = .54
HEADING = (400, 50)
HEADINGS = {GameState.SETTINGS: "menu_settings", GameState.THEMES: "themes_title",
            GameState.LEADERBOARD: "menu_records", GameState.ACHIEVEMENTS: "menu_achievements",
            GameState.UPGRADES: "menu_upgrades", GameState.CONTROLS: "controls",
            GameState.STATISTICS: "statistics"}


def smooth(t):
    t = min(1., max(0., t))
    return t*t*(3-2*t)


def animated_glyph(image, alpha, radius):
    """Сглаживаем альфа-канал с запасом по краям, не меняя разрешение."""
    if radius > .05:
        pad = math.ceil(3*radius)
        tile = pygame.Surface((image.get_width()+2*pad, image.get_height()+2*pad), pygame.SRCALPHA)
        image.set_alpha(255)
        tile.blit(image, (pad,pad))
        image = defocus(tile, radius)
    image.set_alpha(round(alpha))
    return image


class Menu:
    def __init__(self):
        self.label = FONTS.font(40)
        self.link = FONTS.font(28)
        self.small = FONTS.font(22)
        self.play = FONTS.font(88)
        self.focus = 0.0
        self.hover = {}
        self.blur_key = self.blurred_menu = None
        self.origins = {}
        self.source = self.frame_source = CENTER
        self.anchor = None
        self.previous = None
        self.elapsed = 0
        self.picker = None
        self.open = False
        self.spread = self.scroll = 0
        self.dt = 0
        self.back = False
        self.elements = []
        self.departing = []
        self.frame_state = GameState.MENU
        self.frame_age = self.elapsed
        self.cascade = 0.
        self.heading = self.title_bounds = self.flight = None
        self.title_text = None
        self.overlay = None
        self.origin = CENTER
        self.origin_sizes = {}

    def transition(self, canvas, old, new, back):
        # При быстром возврате продолжаем с текущей позиции надписи.
        prior = self.title_pose() if self.heading == old and not self.back else None
        self.elapsed = 0.
        self.back = back
        if not back:
            self.origins[new] = self.anchor or CENTER
        self.origin = self.origins.get(old if back else new, CENTER)
        self.source = self.origin
        page = old if back else new
        self.heading = page if page in HEADINGS and page in self.origins else None
        if self.heading:
            source = self.origin
            if not back:
                item = next((b for b in self.elements if b[1] == source), None)
                self.origin_sizes[page] = item[3] if item else 28.
            small = self.origin_sizes.get(page,28.)
            self.flight = ((prior or (HEADING,54.)), (source,28.)) if back else (
                (source,small), (HEADING,54.))
        self.capture(canvas)
        self.anchor = None
        self.hover.clear()
        self.blur_key = self.blurred_menu = None
        self.picker = None
        self.open = False
        self.spread = self.focus = 0

    def capture(self, canvas):
        self.departing = []
        if not self.back and not self.heading:
            self.previous = canvas.copy()
            return
        # Собираем слой заново из букв. Вырезание прямоугольников стирало
        # соседние надписи там, где их границы пересекались.
        self.previous = pygame.Surface(canvas.get_size())
        k = pixel_scale(canvas)
        if not self.back and self.title_bounds and self.title_text:
            title = raster_text(self.title_text,FONTS.title,WHITE,k)
            title.set_alpha(255)
            self.previous.blit(title,self.title_bounds)
        for rect, center, text, size, alpha in self.elements:
            if self.back:
                pos = tuple(v/k for v in rect.center)
                self.departing.append((pos, text, size, alpha, math.dist(pos,self.origin)))
            elif center != self.origin:
                glyph = raster_text(text,self.link,WHITE,k*size/28)
                glyph.set_alpha(alpha)
                self.previous.blit(glyph,glyph.get_rect(center=rect.center))

    def title_pose(self):
        (start, a), (end, b) = self.flight
        u = ease_out_cubic(self.elapsed / DURATION)
        return pygame.Vector2(start).lerp(end,u), a+(b-a)*u

    def draw_heading(self, surf, state, text, y):
        if state in HEADINGS:
            text = t(HEADINGS[state])
        if self.heading == state and not self.back:
            return
        k = pixel_scale(surf)
        glyph = raster_text(text,FONTS.title,WHITE,k)
        glyph.set_alpha(255)
        self.title_text = text
        self.title_bounds = glyph.get_rect(center=pixels(k,400,y))
        surf.blit(glyph,self.title_bounds)

    def return_progress(self, distance, farthest):
        # Тот же порядок, что при раскрытии. Последний пункт успевает до конца перехода.
        delay = .18 * distance/max(1,farthest)
        return ease_out_cubic((self.elapsed-delay)/.35)

    def moving_text(self, canvas):
        if not self.heading and not self.departing:
            return None
        if self.overlay is None or self.overlay.get_size() != canvas.get_size():
            self.overlay = pygame.Surface(canvas.get_size())
        plane = self.overlay
        plane.fill(0)
        k = pixel_scale(plane)
        farthest = max((b[-1] for b in self.departing), default=0.)
        for center, text, size, alpha, distance in self.departing:
            u = self.return_progress(distance, farthest)
            if u >= 1:
                continue
            pos = pygame.Vector2(center).lerp(self.origin, u)
            image = raster_text(text,self.link,WHITE,k*size/28*(1-.86*u))
            image = animated_glyph(image, alpha*(1-smooth((u-.36)/.64)), 3*k*u*u)
            plane.blit(image, image.get_rect(center=pixels(k,*pos)))
        if self.heading:
            pos, size = self.title_pose()
            glyph = raster_text(t(HEADINGS[self.heading]),self.link,WHITE,k*size/28)
            motion = 4*(self.elapsed/DURATION)*(1-self.elapsed/DURATION)
            glyph = animated_glyph(glyph, 255-40*motion, .85*k*motion)
            plane.blit(glyph,glyph.get_rect(center=pixels(k,*pos)))
            self.title_bounds = glyph.get_rect(center=pixels(k,*pos))
        return plane

    def begin_frame(self, state, fall_time=0.):
        self.frame_state = state
        self.frame_source = (WIDTH//2, HEIGHT) if state == GameState.COLLAPSE else self.source
        self.frame_age = fall_time-1.14 if state == GameState.COLLAPSE else self.elapsed
        self.elements.clear()
        self.title_bounds = self.title_text = None

    def delay(self, center):
        return math.dist(center, self.frame_source) / CASCADE_SPEED

    def entrance(self, center, game=None):
        age = self.frame_age
        if self.back and self.previous is not None:
            age -= .09*(1-smooth(self.elapsed/DURATION))
        t = min(1., max(0., (age-self.delay(center))/SETTLE_TIME))
        return ease_out_cubic(t), smooth(t)

    def displacement(self, center, travel):
        # Элемент стартует ближе к источнику, на линии от нажатой кнопки.
        if travel == 1:
            return 0, 0
        delta = pygame.Vector2(self.frame_source) - center
        return pixels((1-travel)*min(.82, 54/max(1,delta.length())), *delta)

    @property
    def blend(self):
        if self.previous is None:
            return 1.
        return ease_out_cubic(self.elapsed/DURATION) if self.back else smooth(self.elapsed/DURATION)

    def composite(self, canvas, overlay):
        if self.previous is not None:
            dissolve(canvas, self.previous, self.blend)
        if overlay is not None:
            canvas.blit(overlay,(0,0),special_flags=pygame.BLEND_RGB_ADD)

    def update(self, dt):
        self.dt = dt
        self.elapsed += dt
        if self.elapsed >= DURATION:
            self.previous = self.heading = self.flight = None
            self.departing.clear()
        self.anchor = None
        self.scroll *= math.exp(-16 * dt)
        if abs(self.scroll) < .002:
            self.scroll = 0
        if self.picker:
            self.timer += dt
            self.cascade = max(0., min(.42, self.cascade + (dt if self.open else -dt)))
            time = min(1, self.timer / .42)
            self.spread = self.start + (int(self.open) - self.start) * ease_out_cubic(time)
            fade = 1 - (1-time)**2 if self.open else time**2
            self.focus = self.start_focus + (int(self.open) - self.start_focus) * fade
            if not self.open and time >= 1:
                self.picker = None

    def toggle(self, kind=None):
        if kind and kind != self.picker:
            self.scroll = self.spread = self.focus = self.cascade = 0
        self.picker = kind or self.picker
        self.open = bool(kind)
        self.blur_key = self.blurred_menu = None
        self.start_focus = self.focus
        self.opened_for = self.cascade
        self.start = self.spread
        self.timer = 0

    def turn(self, game, step):
        options = MODE_ORDER if self.picker == "mode" else DIFFICULTIES
        key = "selected_" + self.picker
        if self.picker == "difficulty":
            game.is_tester_mode = False
        index = options.index(getattr(game, key))
        new_value = options[(index + step) % len(options)]
        setattr(game, key, new_value)
        game.settings[key] = new_value.value if self.picker == "mode" else new_value
        storage.save_settings(game.settings)
        self.scroll = max(-2, min(2, self.scroll + step))
        game.sound.play("scroll")

    def text(self, surf, text, font, color, pos, center=False, right=False, alpha=None):
        """Все строки и подписи проходят тот же каскад, что и кнопки."""
        k = pixel_scale(surf)
        anchor = "center" if center else "topright" if right else "topleft"
        image = raster_text(text, font, WHITE, k)
        target = image.get_rect(**{anchor: pixels(k,*pos)})
        rect = pygame.Rect(pixels(1/k, *target))
        travel, visibility = self.entrance(rect.center)
        if not text or not visibility or alpha == 0:
            return rect
        scale = .82+.18*travel
        if scale < 1:
            image = raster_text(text, font, WHITE, k*scale)
        intensity = color[0] * visibility * (1 if alpha is None else alpha/255)
        image = animated_glyph(image, intensity, 3*k*(1-visibility))
        dx, dy = self.displacement(rect.center, travel)
        bounds = image.get_rect(center=target.move(pixels(k,dx,dy)).center)
        surf.blit(image, bounds)
        self.elements.append((bounds, rect.center, text, FONTS.sizes[font]*scale, round(intensity)))
        return rect

    def button(self, game, surf, text, rect, font=None, enabled=True, opacity=1, scale=1, key=None, extra_bottom=0, offset=(0, 0)):
        box = pygame.Rect(rect)
        is_option = key is not None
        if self.back and self.heading and box.center == self.origin and self.frame_state != self.heading:
            return False
        travel, visibility = (1., 1.) if is_option or self.picker else self.entrance(box.center, game)
        if not visibility:
            return False
        scale *= .78 + .22 * travel
        opacity *= visibility
        shift = self.displacement(box.center, travel)
        hitbox = box.move(shift)
        hitbox.height += extra_bottom
        hit = enabled and visibility > .45 and game.state != GameState.COLLAPSE and hitbox.collidepoint(game.mouse_pos)
        key = key or box.center
        zoom = self.hover.get(key, 0)
        zoom += (int(hit) - zoom) * (1 - math.exp(-18 * self.dt))
        if abs(int(hit)-zoom) < .002:
            zoom = int(hit)
        self.hover[key] = zoom
        font = font or self.link
        k = pixel_scale(game.canvas)
        size = min(scale * (1 + .105 * zoom), (box.width - 3) / max(1, font.size(text)[0]))
        image = raster_text(text, font, WHITE, size*k)
        alpha = round(255 * min(1, opacity + .18 * zoom * opacity))
        image = animated_glyph(image, alpha, 3*k*(1-visibility))
        cx, cy = pixels(k, *box.move(shift).center)
        bounds = image.get_rect(center=(cx-offset[0], cy-offset[1]))
        surf.blit(image, bounds)
        if not is_option:
            self.elements.append((bounds, box.center, text, FONTS.sizes[font]*size, alpha))
        if hit and game.click:
            game.click = False
            self.anchor = box.center
            if not is_option:
                game.sound.play("back" if text == t("back") else "ui")
            return True
        return False

    def selector(self, game, surf, kind, x):
        modes = kind == "mode"
        options = MODE_ORDER if modes else DIFFICULTIES
        value = game.selected_mode if modes else game.selected_difficulty
        locked = not modes and game.selected_mode == GameMode.CAMPAIGN
        def label(item):
            return t("mode_" + item.value if modes else "diff_" + item)

        spread = self.spread if self.picker == kind else 0
        focus = self.focus if self.picker == kind else 0
        if not focus:
            title = t("menu_" + kind)
            if self.button(game, surf, title, (x-110, 265, 220, 70), self.label,
                           not locked and spread < .1, (1-focus) * (.55 if locked else 1), 1-.2*spread, extra_bottom=20):
                self.toggle(kind)
        if focus < .32:
            caption = label(value)
            if not modes:
                if game.is_tester_mode:
                    caption = t("diff_tester")
                elif locked:
                    caption = t("auto")
            self.text(surf, caption, self.small, WHITE, (x,336), center=True,
                      alpha=round(165*(1-smooth(focus/.32))))
        if not focus:
            return
        k = pixel_scale(surf)
        column = pygame.Rect(pixels(k, x-125, 90, 250, 420))
        base = surf.subsurface(column)
        # Сама подпись селектора становится заголовком раскрытого списка.
        title = t("menu_" + kind)
        u = spread
        glyph = raster_text(title,self.label,WHITE,k*(1-.24*u))
        motion = 4*u*(1-u)
        glyph = animated_glyph(glyph, 255-40*motion, .85*k*motion)
        surf.blit(glyph,glyph.get_rect(center=pixels(k,x,300-210*u)))
        choices = pygame.Surface(column.size)
        # Циклические расстояния позволяют прокручивать через начало списка.
        count = len(options)
        for i, item in enumerate(options):
            delta = i - options.index(value)
            d = (delta + self.scroll + count/2) % count - count/2
            distance = abs(d)
            if distance >= 3.5:
                continue
            edge = min(1, (count/2-distance)*2)
            # В обоих направлениях сначала центр, затем пары соседей.
            target = 179 * math.sin(d*.39)
            lag = abs(target)/1000
            if self.open:
                stage = ease_out_cubic((self.cascade-lag)/.24)
            else:
                initial = ease_out_cubic((self.opened_for-lag)/.24)
                stage = initial * (1-ease_out_cubic((self.timer-lag)/.24))
            y = round(300 + stage * target)
            opacity = smooth(stage/.35) * focus * max(0, 1-distance/3.5)**1.25 * edge
            scale = (.58+.42*stage) * (1-.145*distance)
            if self.button(game, choices, label(item), (x-110, y-23, 220, 46), self.label,
                           self.open and stage > .75 and spread > .7, opacity, scale, (kind,i), offset=column.topleft):
                self.turn(game, (delta + count//2) % count - count//2)
                self.toggle()
        base.blit(defocus(choices, 4*k*(1-focus)), (0, 0), special_flags=pygame.BLEND_RGB_ADD)

    def blur_background(self, game, surf):
        # В кэш попадает только статичный текст под барабаном. Буквы и сам барабан рисуются отдельно.
        zooms = tuple(value > .5 for key, value in self.hover.items() if isinstance(key[0], int))
        key = (surf.get_size(), self.picker, game.has_save, game.settings["language"],
               game.selected_difficulty, game.selected_mode, game.is_tester_mode, zooms, self.focus)
        if key != self.blur_key:
            self.blur_key = key
            self.blurred_menu = defocus(surf, 2.55*pixel_scale(surf)*self.focus)
        surf.blit(self.blurred_menu, (0,0))

    def draw(self, game, surf):
        if self.button(game, surf, t("menu_settings"), (615, 20, 172, 46)):
            game.change_state(GameState.SETTINGS)
        if self.button(game, surf, t("menu_play"), (264, 258, 272, 84), self.play):
            game.on_play_clicked()
        if game.has_save and self.button(game, surf, t("menu_continue"), (290, 350, 220, 44), opacity=.8):
            game.load_game()
        links = (("records", GameState.LEADERBOARD), ("achievements", GameState.ACHIEVEMENTS),
                 ("upgrades", GameState.UPGRADES))
        for i, (name, state) in enumerate(links):
            if self.button(game, surf, t("menu_"+name), (118+i*188, 531, 188, 50), opacity=.8):
                game.change_state(state)
        active = self.picker
        for kind, x in (("difficulty", 145), ("mode", 655)):
            if active != kind:
                self.selector(game, surf, kind, x)
        if self.picker and self.picker == active:
            if self.focus:
                self.blur_background(game, surf)
            self.selector(game, surf, self.picker, 655 if self.picker == "mode" else 145)
            # «Назад» и пояснение следуют за остальными пунктами к селектору.
            x = 655 if self.picker == "mode" else 145
            u = 1-self.spread if self.open else ease_out_cubic((self.timer-.18)/.24)
            back = (330+round((x-400)*u),20+round(257*u),140,46)
            opacity = self.focus * (1-smooth((u-.72)/.28))
            if self.button(game, surf, t("back"), back, enabled=self.open, opacity=opacity, scale=1-.75*u) or (self.open and game.click):
                if game.click:
                    game.sound.play("back")
                game.click = False
                self.toggle()
            tip = t("mode_"+game.selected_mode.value+"_desc") if self.picker == "mode" else t("tip_diff_"+game.selected_difficulty)
            for i, line in enumerate(wrap_text(tip, self.small, 330)):
                draw_text(surf, line, self.small, WHITE, (400+(x-400)*u, 300-(190-i*25)*(1-u)), center=True, alpha=int(205*opacity))
