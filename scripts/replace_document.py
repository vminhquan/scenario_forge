"""Replace a project document, moving its previous contents into docs/history."""
import argparse
from datetime import datetime
from pathlib import Path
import shutil
import tempfile


def replace_document(root: Path, current: Path, replacement: Path) -> Path | None:
    root = root.resolve(strict=True)
    current = current.resolve()
    replacement = replacement.resolve(strict=True)
    relative = current.relative_to(root)
    if relative.parts[0].startswith('.') or relative.parts[:2] == ('docs', 'history'):
        raise ValueError('Target must be an active project document')
    if current.suffix.lower() not in {'.md', '.xlsx', '.docx', '.pptx', '.pdf', '.png', '.svg'}:
        raise ValueError('Unsupported document type')
    if not replacement.is_file() or replacement == current:
        raise ValueError('Provide a separate, validated replacement file')
    if current.exists() and current.read_bytes() == replacement.read_bytes():
        return None
    current.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=current.parent, delete=False) as stream:
        staged = Path(stream.name)
    archive = None
    try:
        shutil.copy2(replacement, staged)
        if current.exists():
            archive = root / 'docs/history' / datetime.now().strftime('%Y-%m-%d') / relative
            if archive.exists():
                archive = archive.with_name(f'{archive.stem}_{datetime.now():%H%M%S%f}{archive.suffix}')
            archive.parent.mkdir(parents=True, exist_ok=True)
            current.rename(archive)
        try:
            staged.replace(current)
        except Exception:
            if archive is not None:
                archive.rename(current)
            raise
    finally:
        staged.unlink(missing_ok=True)
    return archive


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('current', type=Path)
    parser.add_argument('replacement', type=Path)
    parser.add_argument('--root', type=Path, default=Path(__file__).resolve().parents[1])
    args = parser.parse_args()
    result = replace_document(args.root, args.current, args.replacement)
    print(f'Archived: {result}' if result else 'No previous version archived')
