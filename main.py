from pathlib import Path
from PIL import Image, ImageFilter
from kivy.app import App
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.button import Button
from kivy.uix.label import Label
from kivy.uix.popup import Popup
from kivy.utils import platform

if platform == "android":
    from android.permissions import Permission, request_permissions

IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp"}
SIMILARITY_THRESHOLD = 8


def dhash(img: Image.Image, hash_size: int = 8) -> int:
    gray = img.convert("L").resize((hash_size + 1, hash_size), Image.Resampling.LANCZOS)
    pixels = list(gray.getdata())
    bits = 0
    for row in range(hash_size):
        for col in range(hash_size):
            left = pixels[row * (hash_size + 1) + col]
            right = pixels[row * (hash_size + 1) + col + 1]
            bits = (bits << 1) | (1 if left > right else 0)
    return bits


def hamming_dist(h1: int, h2: int) -> int:
    return (h1 ^ h2).bit_count()


def sharpness_score(img: Image.Image) -> float:
    gray = img.convert("L").resize((320, max(1, int(320 * img.height / max(1, img.width)))))
    edges = gray.filter(ImageFilter.FIND_EDGES)
    vals = list(edges.getdata())
    if not vals:
        return 0.0
    mean = sum(vals) / len(vals)
    return sum((v - mean) ** 2 for v in vals) / len(vals)


def quality_score(path: Path, img: Image.Image) -> tuple:
    pixels = img.width * img.height
    sharp = sharpness_score(img)
    size_kb = path.stat().st_size / 1024
    return (pixels, sharp, size_kb)


class PhotoCleanerUI(BoxLayout):
    def __init__(self, **kwargs):
        super().__init__(orientation="vertical", padding=20, spacing=15, **kwargs)
        self.pairs = []
        self.idx = 0

        self.status_lbl = Label(
            text="Smart Photo Cleaner\nGallery permission dein aur Scan dabaye",
            halign="center",
            valign="middle",
            size_hint_y=0.35,
        )
        self.status_lbl.bind(size=self.status_lbl.setter("text_size"))

        self.info_lbl = Label(
            text="Yahan 2 milti-julti photos ki quality aur details dikhengi.",
            halign="left",
            valign="top",
            size_hint_y=0.4,
        )
        self.info_lbl.bind(size=self.info_lbl.setter("text_size"))

        btn_row = BoxLayout(size_hint_y=0.25, spacing=10)
        self.scan_btn = Button(text="Scan Gallery")
        self.scan_btn.bind(on_press=self.start_scan)

        self.del_btn = Button(text="Delete Kam Achhi", disabled=True)
        self.del_btn.bind(on_press=self.confirm_delete)

        self.skip_btn = Button(text="Skip", disabled=True)
        self.skip_btn.bind(on_press=self.next_pair)

        btn_row.add_widget(self.scan_btn)
        btn_row.add_widget(self.del_btn)
        btn_row.add_widget(self.skip_btn)

        self.add_widget(self.status_lbl)
        self.add_widget(self.info_lbl)
        self.add_widget(btn_row)

    def get_folders(self):
        base = Path("/sdcard")
        folders = [base / "DCIM", base / "Pictures", base / "Download"]
        return [f for f in folders if f.exists()]

    def start_scan(self, _instance):
        if platform == "android":
            request_permissions([
                Permission.READ_EXTERNAL_STORAGE,
                Permission.WRITE_EXTERNAL_STORAGE,
            ])

        folders = self.get_folders()
        if not folders:
            self.status_lbl.text = "Storage folders nahi mile. Permission check karein."
            return

        self.status_lbl.text = "Photos scan ho rahi hain, kripya ruken..."
        records = []
        for folder in folders:
            for p in folder.rglob("*"):
                if p.is_file() and p.suffix.lower() in IMAGE_EXTS:
                    try:
                        with Image.open(p) as im:
                            im.load()
                            q = quality_score(p, im)
                            records.append({
                                "path": p,
                                "dh": dhash(im),
                                "q": q,
                                "w": im.width,
                                "h": im.height,
                                "sharp": round(q[1], 1),
                                "kb": round(q[2], 1),
                            })
                    except Exception:
                        pass

        self.pairs = []
        used = set()
        for i in range(len(records)):
            if i in used:
                continue
            for j in range(i + 1, len(records)):
                if j in used:
                    continue
                if hamming_dist(records[i]["dh"], records[j]["dh"]) <= SIMILARITY_THRESHOLD:
                    a, b = records[i], records[j]
                    keep, remove = (a, b) if a["q"] >= b["q"] else (b, a)
                    self.pairs.append((keep, remove))
                    used.add(j)

        self.idx = 0
        self.status_lbl.text = f"Scan poora: {len(records)} photos, {len(self.pairs)} similar jode mile."
        self.show_current_pair()

    def show_current_pair(self):
        if self.idx >= len(self.pairs):
            self.info_lbl.text = "Sabhi similar jode check ho gaye!"
            self.del_btn.disabled = True
            self.skip_btn.disabled = True
            return

        keep, remove = self.pairs[self.idx]
        self.info_lbl.text = (
            f"Joda {self.idx + 1}/{len(self.pairs)}\n\n"
            f"[ACHHI - RAKHNE KE LIYE]\n{keep['path'].name}\n"
            f"{keep['w']}x{keep['h']} | Sharp: {keep['sharp']} | {keep['kb']} KB\n\n"
            f"[KAM ACHHI - DELETE KE LIYE]\n{remove['path'].name}\n"
            f"{remove['w']}x{remove['h']} | Sharp: {remove['sharp']} | {remove['kb']} KB"
        )
        self.del_btn.disabled = False
        self.skip_btn.disabled = False

    def confirm_delete(self, _instance):
        if self.idx >= len(self.pairs):
            return
        _keep, remove = self.pairs[self.idx]
        box = BoxLayout(orientation="vertical", padding=10, spacing=10)
        box.add_widget(Label(text=f"Kya aap '{remove['path'].name}' ko delete karna chahte hain?"))
        row = BoxLayout(spacing=10, size_hint_y=0.4)
        yes_btn = Button(text="Haan, Delete")
        no_btn = Button(text="Nahi")
        row.add_widget(yes_btn)
        row.add_widget(no_btn)
        box.add_widget(row)

        popup = Popup(title="Permission / Confirmation", content=box, size_hint=(0.85, 0.4))
        yes_btn.bind(on_press=lambda *_: self.do_delete(popup, remove["path"]))
        no_btn.bind(on_press=popup.dismiss)
        popup.open()

    def do_delete(self, popup, target_path: Path):
        popup.dismiss()
        try:
            target_path.unlink()
            self.status_lbl.text = f"Delete ho gaya: {target_path.name}"
        except Exception as e:
            self.status_lbl.text = f"Delete error: {e}"
        self.next_pair(None)

    def next_pair(self, _instance):
        self.idx += 1
        self.show_current_pair()


class SmartPhotoCleanerApp(App):
    def build(self):
        self.title = "Smart Photo Cleaner"
        return PhotoCleanerUI()


if __name__ == "__main__":
    SmartPhotoCleanerApp().run()
                     
