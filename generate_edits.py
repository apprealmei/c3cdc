import os
import random

def read_text_robust(path: str) -> str:
    """
    Read Gutenberg text robustly:
    - Try UTF-8 first
    - If it fails, fall back to latin-1
    """
    try:
        with open(path, "r", encoding="utf-8") as f:
            return f.read()
    except UnicodeDecodeError:
        with open(path, "r", encoding="latin-1") as f:
            return f.read()

def write_text_utf8(path: str, text: str) -> None:
    """Always write output versions as UTF-8 for consistency."""
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)

def generate_version(input_path: str, output_path: str, edit_ratio: float, seed: int = 42) -> None:
    """
    Create a modified version of a text file with a given edit ratio.
    Edits include insert, delete, and replace operations.
    Deterministic due to fixed seed.
    """
    random.seed(seed)

    content = list(read_text_robust(input_path))
    total_chars = len(content)

    if total_chars == 0:
        raise ValueError(f"{input_path} is empty.")

    num_edits = int(total_chars * edit_ratio)

    for _ in range(num_edits):
        edit_type = random.choice(["insert", "delete", "replace"])
        pos = random.randint(0, len(content) - 1)

        if edit_type == "insert":
            content.insert(pos, random.choice("abcdefghijklmnopqrstuvwxyz "))
        elif edit_type == "delete":
            if len(content) > 1:
                content.pop(pos)
        elif edit_type == "replace":
            content[pos] = random.choice("abcdefghijklmnopqrstuvwxyz ")

    write_text_utf8(output_path, "".join(content))
    print(f"Generated {output_path} with {edit_ratio*100:.1f}% edits.")

def process_book_folder(book_folder: str) -> None:
    v0_path = os.path.join(book_folder, "V0.txt")
    if not os.path.exists(v0_path):
        print(f"Skipping {book_folder} (missing V0.txt)")
        return

    # Generate deterministic edits per book, different seeds per ratio for variety but reproducible
    generate_version(v0_path, os.path.join(book_folder, "V1_1percent.txt"), 0.01, seed=101)
    generate_version(v0_path, os.path.join(book_folder, "V2_5percent.txt"), 0.05, seed=505)
    generate_version(v0_path, os.path.join(book_folder, "V3_10percent.txt"), 0.10, seed=1010)

if __name__ == "__main__":
    base_path = os.path.join("datasets", "gutenberg")
    if not os.path.isdir(base_path):
        raise FileNotFoundError(
            f"Folder not found: {base_path}\n"
            "Make sure you created: datasets/gutenberg/<book_folder>/V0.txt"
        )

    for book in os.listdir(base_path):
        book_folder = os.path.join(base_path, book)
        if os.path.isdir(book_folder):
            process_book_folder(book_folder)
