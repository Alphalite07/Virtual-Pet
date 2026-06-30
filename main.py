import sys
import random
import urllib.request
from PyQt6.QtWidgets import QApplication, QMainWindow, QLabel
from PyQt6.QtCore import Qt, QTimer, QRect
from PyQt6.QtGui import QPixmap

class VirtualPet(QMainWindow):
    def __init__(self):
        super().__init__()

        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.Tool)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)

        self.pet_label = QLabel(self)
        self.setFixedSize(120, 120)
        self.pet_label.setFixedSize(120, 120)

        # 1. State Machine
        self.states = {
            "idle": {
                "url": "https://raw.githubusercontent.com/PokeAPI/sprites/master/sprites/pokemon/133.png", # Eevee
                "frames": 1,
                "speed": 300
            },
            "walking": {
                "url": "https://raw.githubusercontent.com/PokeAPI/sprites/master/sprites/pokemon/25.png", # Pikachu
                "frames": 1,
                "speed": 100
            }
        }

        # 2. Pre-load Assets
        self.pixmaps = {}
        for state_name, data in self.states.items():
            image_data = urllib.request.urlopen(data["url"]).read()
            pixmap = QPixmap()
            pixmap.loadFromData(image_data)
            self.pixmaps[state_name] = pixmap

        self.frame_width = 120
        self.frame_height = 120
        self.current_frame = 0
        
        # --- Movement Variables ---
        self.velocity_x = 0
        self.velocity_y = 0
        
        # 3. Timers
        self.anim_timer = QTimer(self)
        self.anim_timer.timeout.connect(self.update_frame)
        
        self.logic_timer = QTimer(self)
        self.logic_timer.timeout.connect(self.decide_next_action)
        self.logic_timer.start(3000)

        # --- The Movement Timer ---
        # Runs every 30ms (~33 FPS) for smooth physical window movement
        self.movement_timer = QTimer(self)
        self.movement_timer.timeout.connect(self.move_window)
        self.movement_timer.start(30)

        self.current_state = None
        self.change_state("idle")
        self.old_pos = None

    def change_state(self, new_state):
        if self.current_state == new_state:
            return

        self.current_state = new_state
        self.current_frame = 0 
        
        # --- Handle Movement Logic on State Change ---
        if self.current_state == "walking":
            # Pick a random direction (-3 to 3 pixels per frame, skipping 0 so it doesn't stand still)
            self.velocity_x = random.choice([-3, -2, 2, 3])
            self.velocity_y = random.choice([-2, -1, 1, 2])
        else:
            # Stop moving if we enter any state other than walking
            self.velocity_x = 0
            self.velocity_y = 0
            
        speed = self.states[self.current_state]["speed"]
        self.anim_timer.start(speed)
        self.update_frame()

    def decide_next_action(self):
        choices = ["idle", "walking"]
        weights = [0.6, 0.4] 
        next_state = random.choices(choices, weights=weights)[0]
        self.change_state(next_state)

    def move_window(self):
        """Calculates window position and prevents walking off the screen."""
        if self.current_state != "walking":
            return

        current_x = self.x()
        current_y = self.y()
        
        new_x = current_x + self.velocity_x
        new_y = current_y + self.velocity_y

        # Get the dimensions of the user's current screen
        screen_geo = self.screen().availableGeometry()

        # Boundary Check X: If it hits the left or right edge, reverse direction
        if new_x < 0 or new_x > screen_geo.width() - self.width():
            self.velocity_x *= -1
            new_x = max(0, min(new_x, screen_geo.width() - self.width()))

        # Boundary Check Y: If it hits the top or bottom edge, reverse direction
        if new_y < 0 or new_y > screen_geo.height() - self.height():
            self.velocity_y *= -1
            new_y = max(0, min(new_y, screen_geo.height() - self.height()))

        self.move(new_x, new_y)

    def update_frame(self):
        state_data = self.states[self.current_state]
        pixmap = self.pixmaps[self.current_state]
        
        x_pos = self.current_frame * self.frame_width
        crop_rect = QRect(x_pos, 0, self.frame_width, self.frame_height)
        
        current_pixmap = pixmap.copy(crop_rect)
        self.pet_label.setPixmap(current_pixmap)
        
        if state_data["frames"] > 0:
            self.current_frame = (self.current_frame + 1) % state_data["frames"]

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.old_pos = event.globalPosition().toPoint()

    def mouseMoveEvent(self, event):
        if self.old_pos is not None:
            delta = event.globalPosition().toPoint() - self.old_pos
            self.move(self.pos() + delta)
            self.old_pos = event.globalPosition().toPoint()

    def mouseReleaseEvent(self, event):
        self.old_pos = None

if __name__ == '__main__':
    app = QApplication(sys.argv)
    pet = VirtualPet()
    pet.show()
    sys.exit(app.exec())