import sys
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

        # --- Animation Setup ---
        
        # 1. Load the entire sprite sheet into memory
        # (Replace with your actual file path later)
        self.sprite_sheet = QPixmap("assets/dog_idle.png")
        
        # 2. Define the dimensions of a SINGLE frame
        self.frame_width = 120
        self.frame_height = 120
        self.total_frames = 4  # How many frames are in this specific animation
        self.current_frame = 0

        # 3. Create the animation timer (The heartbeat)
        self.anim_timer = QTimer(self)
        self.anim_timer.timeout.connect(self.update_frame)
        
        # Start the timer. 150ms per frame gives a smooth, relaxed ~6.5 FPS
        # Lower this number for faster animations (like running)
        self.anim_timer.start(150)

        # Variables for manual dragging (from the previous step)
        self.old_pos = None

    def update_frame(self):
        """Called every 150ms by the timer to draw the next frame."""
        
        # Calculate the X coordinate of the current frame on the sprite sheet
        x_pos = self.current_frame * self.frame_width
        
        # Create a "crop rectangle" for the current frame
        crop_rect = QRect(x_pos, 0, self.frame_width, self.frame_height)
        
        # Extract just that specific frame from the master sprite sheet
        current_pixmap = self.sprite_sheet.copy(crop_rect)
        
        # Display it on our label
        self.pet_label.setPixmap(current_pixmap)
        
        # Loop back to the first frame if we hit the end
        self.current_frame = (self.current_frame + 1) % self.total_frames

    # --- Manual Window Dragging Logic (Same as before) ---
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