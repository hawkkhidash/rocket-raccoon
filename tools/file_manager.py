"""Permission-controlled file management, search, duplicate detection, and organization."""

from __future__ import annotations

import hashlib
import os
import re
import shutil
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

from send2trash import send2trash

from tools.permissions import ConfirmationRequest, PermissionErrorBlocked, PermissionGuard

TEXT_EXTENSIONS = {
    ".txt", ".md", ".json", ".csv", ".log", ".py", ".ps1",
    ".bat", ".ini", ".cfg", ".yaml", ".yml", ".xml", ".html", ".css", ".js",
}

ORGANIZE_CATEGORIES: dict[str, set[str]] = {
    "Images": {".png", ".jpg", ".jpeg", ".gif", ".bmp", ".webp", ".svg", ".ico", ".heic"},
    "Documents": {".pdf", ".doc", ".docx", ".txt", ".md", ".rtf", ".odt", ".xlsx", ".xls", ".pptx", ".ppt", ".csv"},
    "Videos": {".mp4", ".mkv", ".avi", ".mov", ".wmv", ".webm"},
    "Audio": {".mp3", ".wav", ".flac", ".aac", ".ogg", ".m4a"},
    "Archives": {".zip", ".rar", ".7z", ".tar", ".gz"},
    "Installers": {".exe", ".msi", ".msix"},
    "Code": {".py", ".js", ".ts", ".html", ".css", ".json", ".yaml", ".yml", ".ps1", ".sh"},
}


def _human_size(num_bytes: int) -> str:
    value = float(num_bytes)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if value < 1024.0 or unit == "TB":
            return f"{value:.1f} {unit}" if unit != "B" else f"{int(value)} B"
        value /= 1024.0
    return f"{num_bytes} B"


def _file_sha256(path: Path, chunk_size: int = 65536) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while True:
            chunk = f.read(chunk_size)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


class FileManager:
    """Secure file operations constrained to allowed user directories."""

    def __init__(self, guard: PermissionGuard) -> None:
        self.guard = guard

    def _entry_info(self, p: Path) -> dict[str, Any]:
        stat = p.stat()
        return {
            "name": p.name,
            "path": str(p),
            "is_dir": p.is_dir(),
            "size_bytes": 0 if p.is_dir() else stat.st_size,
            "size_human": "<DIR>" if p.is_dir() else _human_size(stat.st_size),
            "modified": datetime.fromtimestamp(stat.st_mtime).strftime("%Y-%m-%d %H:%M"),
            "modified_ts": stat.st_mtime,
            "extension": p.suffix.lower(),
        }

    def open_path(self, path_or_name: str, launcher: Callable[[str], None] | None = None) -> dict[str, Any]:
        """Open an allowed folder in Windows Explorer or launch an allowed file in its default app."""
        raw = (path_or_name or "").strip().strip('"').strip("'")
        if not raw:
            return {"ok": False, "error": "Folder or file path cannot be empty."}

        low = raw.lower()
        prefer_dir = any(k in low for k in ("folder", "directory", "dir"))
        cleaned = re.sub(r"^(?:the|my|a|an)\s+", "", low).strip()
        cleaned = re.sub(r"^(?:folder|directory)\s+(?:called|named)?\s*", "", cleaned).strip()
        cleaned = re.sub(r"\s+(?:folder|directory)$", "", cleaned).strip()
        singular_aliases = {
            "download": "downloads",
            "document": "documents",
            "picture": "pictures",
            "photo": "pictures",
            "photos": "pictures",
            "video": "videos",
        }
        lookup_term = singular_aliases.get(cleaned, cleaned) or raw

        target: Path | None = None
        for candidate_str in dict.fromkeys([raw, lookup_term]):
            cand_p = Path(candidate_str).expanduser()
            try:
                resolved = self.guard.resolve_user_path(candidate_str)
                if resolved.exists():
                    target = resolved
                    break
            except PermissionErrorBlocked as exc:
                if cand_p.is_absolute():
                    return {"ok": False, "error": str(exc)}
                continue
            except ValueError:
                continue

        # Also check direct child of any configured allowed root before recursive search
        if target is None:
            for root in self.guard.get_allowed_roots():
                for candidate_str in dict.fromkeys([lookup_term, raw]):
                    direct = (root / candidate_str).resolve()
                    try:
                        self.guard.validate_path_allowed(direct)
                        if direct.exists():
                            target = direct
                            break
                    except PermissionErrorBlocked:
                        continue
                if target is not None:
                    break

        # Also search allowed roots by folder/file name (e.g. "open Gaming folder" -> Desktop/Gaming)
        if target is None:
            term_l = lookup_term.lower()
            dir_exact: list[Path] = []
            dir_partial: list[Path] = []
            file_exact: list[Path] = []
            file_partial: list[Path] = []
            scanned = 0
            for root in self.guard.get_allowed_roots():
                if not root.exists():
                    continue
                if root.name.lower() == term_l:
                    dir_exact.append(root)
                for item in root.rglob("*"):
                    if scanned >= 6000:
                        break
                    scanned += 1
                    if self.guard.is_sensitive_or_system_path(item):
                        continue
                    iname = item.name.lower()
                    istemp = item.stem.lower()
                    if item.is_dir():
                        if iname == term_l:
                            dir_exact.append(item)
                        elif term_l in iname:
                            dir_partial.append(item)
                    elif not prefer_dir:
                        if iname == term_l or istemp == term_l:
                            file_exact.append(item)
                        elif term_l in iname:
                            file_partial.append(item)

            ordered = dir_exact + dir_partial + ([] if prefer_dir else file_exact + file_partial)
            for cand in ordered:
                try:
                    self.guard.validate_path_allowed(cand)
                    target = cand
                    break
                except PermissionErrorBlocked:
                    continue

        if target is None or not target.exists():
            return {"ok": False, "error": f"Could not find folder or file '{raw}' inside your allowed directories."}

        try:
            open_fn = launcher or os.startfile
            open_fn(str(target))
            kind = "folder" if target.is_dir() else "file"
            self.guard.audit("open_path", str(target), "success", kind)
            return {"ok": True, "path": str(target), "name": target.name, "kind": kind}
        except Exception as exc:
            self.guard.audit("open_path", str(target), "error", str(exc))
            return {"ok": False, "error": f"Failed to open '{target}': {exc}"}

    def list_directory(self, directory: str, sort_by: str = "name", limit: int = 120) -> dict[str, Any]:
        try:
            target = self.guard.resolve_user_path(directory)
        except (PermissionErrorBlocked, ValueError) as exc:
            return {"ok": False, "error": str(exc)}

        if not target.exists():
            return {"ok": False, "error": f"Directory does not exist: {target}"}
        if not target.is_dir():
            return {"ok": False, "error": f"Not a directory: {target}"}

        entries: list[dict[str, Any]] = []
        for child in target.iterdir():
            if self.guard.is_sensitive_or_system_path(child):
                continue
            try:
                entries.append(self._entry_info(child))
            except OSError:
                continue

        if sort_by == "size":
            entries.sort(key=lambda e: (e["is_dir"], -e["size_bytes"], e["name"].lower()))
        elif sort_by == "modified":
            entries.sort(key=lambda e: (-e["modified_ts"], e["name"].lower()))
        else:
            entries.sort(key=lambda e: (not e["is_dir"], e["name"].lower()))

        return {
            "ok": True,
            "directory": str(target),
            "total_items": len(entries),
            "items": entries[:limit],
        }

    def search_files(
        self,
        query: str = "",
        directory: str = "",
        extension: str = "",
        sort_by: str = "modified",
        max_results: int = 30,
        search_content: bool = True,
    ) -> dict[str, Any]:
        """Search files across one directory or all allowed directories."""
        roots: list[Path] = []
        if directory:
            try:
                roots = [self.guard.resolve_user_path(directory)]
            except (PermissionErrorBlocked, ValueError) as exc:
                return {"ok": False, "error": str(exc)}
        else:
            roots = self.guard.get_allowed_roots()

        q = (query or "").strip().lower()
        ext = (extension or "").strip().lower()
        if ext and not ext.startswith("."):
            ext = "." + ext

        matches: list[dict[str, Any]] = []
        content_candidates: list[Path] = []
        scanned = 0
        max_scan = 8000  # Keep search lightweight on 8GB RAM laptops

        for root in roots:
            if not root.exists():
                continue
            for item in root.rglob("*"):
                if scanned >= max_scan:
                    break
                scanned += 1
                if self.guard.is_sensitive_or_system_path(item):
                    continue
                try:
                    if ext and (item.is_dir() or item.suffix.lower() != ext):
                        continue
                    name_match = (not q) or (q in item.name.lower())
                    if name_match:
                        matches.append(self._entry_info(item))
                    elif search_content and q and item.is_file() and item.suffix.lower() in (".txt", ".md", ".pdf", ".docx"):
                        if item.stat().st_size <= 8 * 1024 * 1024:
                            content_candidates.append(item)
                except OSError:
                    continue

        # Secondary lightweight content scan if filename didn't match enough items
        if search_content and q and len(matches) < max_results and content_candidates:
            for cand in content_candidates[:40]:
                try:
                    text_res = self.read_document(str(cand), max_chars=4000, audit_log=False)
                    if text_res.get("ok") and q in text_res.get("content", "").lower():
                        info = self._entry_info(cand)
                        info["matched_in"] = "content"
                        matches.append(info)
                        if len(matches) >= max_results:
                            break
                except Exception:
                    continue

        if sort_by == "size":
            matches.sort(key=lambda e: -e["size_bytes"])
        elif sort_by == "name":
            matches.sort(key=lambda e: e["name"].lower())
        else:
            matches.sort(key=lambda e: -e["modified_ts"])

        return {
            "ok": True,
            "query": query,
            "extension": ext,
            "scanned_items": scanned,
            "results": matches[:max_results],
        }

    def create_folder(self, path: str) -> dict[str, Any]:
        try:
            target = self.guard.resolve_user_path(path)
        except (PermissionErrorBlocked, ValueError) as exc:
            return {"ok": False, "error": str(exc)}

        try:
            target.mkdir(parents=True, exist_ok=True)
            self.guard.audit("create_folder", str(target), "success")
            return {"ok": True, "path": str(target)}
        except OSError as exc:
            return {"ok": False, "error": f"Failed to create folder: {exc}"}

    def create_text_file(self, path: str, content: str = "", overwrite: bool = False) -> dict[str, Any]:
        try:
            target = self.guard.resolve_user_path(path)
        except (PermissionErrorBlocked, ValueError) as exc:
            return {"ok": False, "error": str(exc)}

        if target.exists():
            if not overwrite:
                req = ConfirmationRequest(
                    action="overwrite_file",
                    title=f"Overwrite {target.name}?",
                    summary=f"'{target}' already exists. Do you want to overwrite its contents?",
                    details=[f"Path: {target}", f"Existing size: {_human_size(target.stat().st_size)}"],
                    risk_level="medium",
                )
                if not self.guard.request_confirmation(
                    req, setting_flag=self.guard.config.settings.confirm_overwrite
                ):
                    return {"ok": False, "cancelled": True, "error": "File overwrite cancelled by user."}

        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(content, encoding="utf-8")
            self.guard.audit("create_text_file", str(target), "success")
            return {"ok": True, "path": str(target), "bytes_written": len(content.encode("utf-8"))}
        except OSError as exc:
            return {"ok": False, "error": f"Failed to write file: {exc}"}

    def rename_file(self, path: str, new_name: str) -> dict[str, Any]:
        try:
            src = self.guard.resolve_user_path(path)
        except (PermissionErrorBlocked, ValueError) as exc:
            return {"ok": False, "error": str(exc)}

        if not src.exists():
            return {"ok": False, "error": f"Source does not exist: {src}"}
        if not new_name or any(sep in new_name for sep in ("/", "\\", "..")):
            return {"ok": False, "error": "New name must be a plain filename without path separators."}

        # Preserve extension if user passed a bare name without extension for a file
        dest_name = new_name.strip()
        if src.is_file() and "." not in dest_name and src.suffix:
            dest_name += src.suffix

        dest = (src.parent / dest_name).resolve()
        try:
            self.guard.validate_path_allowed(dest)
        except PermissionErrorBlocked as exc:
            return {"ok": False, "error": str(exc)}

        if dest.exists() and dest != src:
            req = ConfirmationRequest(
                action="overwrite_file",
                title=f"Replace {dest.name}?",
                summary=f"Target '{dest.name}' already exists. Replace it?",
                details=[f"Source: {src}", f"Destination: {dest}"],
                risk_level="medium",
            )
            if not self.guard.request_confirmation(
                req, setting_flag=self.guard.config.settings.confirm_overwrite
            ):
                return {"ok": False, "cancelled": True, "error": "Rename cancelled by user."}

        try:
            src.rename(dest)
            self.guard.audit("rename_file", f"{src} -> {dest}", "success")
            return {"ok": True, "old_path": str(src), "new_path": str(dest)}
        except OSError as exc:
            return {"ok": False, "error": f"Failed to rename: {exc}"}

    def copy_file(self, source: str, destination: str) -> dict[str, Any]:
        try:
            src = self.guard.resolve_user_path(source)
            dst = self.guard.resolve_user_path(destination)
        except (PermissionErrorBlocked, ValueError) as exc:
            return {"ok": False, "error": str(exc)}

        if not src.exists():
            return {"ok": False, "error": f"Source not found: {src}"}

        final_dst = (dst / src.name) if dst.is_dir() else dst
        if final_dst.exists():
            req = ConfirmationRequest(
                action="overwrite_file",
                title=f"Overwrite {final_dst.name}?",
                summary=f"Destination '{final_dst}' already exists. Overwrite it?",
                details=[f"Source: {src}", f"Destination: {final_dst}"],
                risk_level="medium",
            )
            if not self.guard.request_confirmation(
                req, setting_flag=self.guard.config.settings.confirm_overwrite
            ):
                return {"ok": False, "cancelled": True, "error": "Copy cancelled by user."}

        try:
            final_dst.parent.mkdir(parents=True, exist_ok=True)
            if src.is_dir():
                shutil.copytree(src, final_dst, dirs_exist_ok=True)
            else:
                shutil.copy2(src, final_dst)
            self.guard.audit("copy_file", f"{src} -> {final_dst}", "success")
            return {"ok": True, "source": str(src), "destination": str(final_dst)}
        except OSError as exc:
            return {"ok": False, "error": f"Copy failed: {exc}"}

    def move_file(self, source: str, destination: str) -> dict[str, Any]:
        try:
            src = self.guard.resolve_user_path(source)
            dst = self.guard.resolve_user_path(destination)
        except (PermissionErrorBlocked, ValueError) as exc:
            return {"ok": False, "error": str(exc)}

        if not src.exists():
            return {"ok": False, "error": f"Source not found: {src}"}

        final_dst = (dst / src.name) if dst.is_dir() else dst
        if final_dst.exists():
            req = ConfirmationRequest(
                action="overwrite_file",
                title=f"Overwrite {final_dst.name}?",
                summary=f"Destination '{final_dst}' already exists. Overwrite it?",
                details=[f"Source: {src}", f"Destination: {final_dst}"],
                risk_level="medium",
            )
            if not self.guard.request_confirmation(
                req, setting_flag=self.guard.config.settings.confirm_overwrite
            ):
                return {"ok": False, "cancelled": True, "error": "Move cancelled by user."}

        try:
            final_dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(src), str(final_dst))
            self.guard.audit("move_file", f"{src} -> {final_dst}", "success")
            return {"ok": True, "source": str(src), "destination": str(final_dst)}
        except OSError as exc:
            return {"ok": False, "error": f"Move failed: {exc}"}

    def delete_file(self, path: str, permanent: bool = False) -> dict[str, Any]:
        """Delete a file/folder. Always asks confirmation for permanent deletion or when configured."""
        try:
            target = self.guard.resolve_user_path(path)
        except (PermissionErrorBlocked, ValueError) as exc:
            return {"ok": False, "error": str(exc)}

        if not target.exists():
            return {"ok": False, "error": f"Path does not exist: {target}"}

        # Prevent deleting root allowed folders directly (e.g. Desktop itself)
        if target in self.guard.get_allowed_roots():
            return {"ok": False, "error": f"Refusing to delete protected user root folder '{target}'."}

        mode_label = "PERMANENTLY DELETE (cannot be undone)" if permanent else "Move to Recycle Bin"
        req = ConfirmationRequest(
            action="delete_file",
            title=f"{'Permanently Delete' if permanent else 'Trash'} {target.name}?",
            summary=f"Action: {mode_label}\nTarget: {target}",
            details=[
                f"Type: {'Folder' if target.is_dir() else 'File'}",
                f"Path: {target}",
            ],
            risk_level="high" if permanent else "medium",
        )
        # Permanent deletion ALWAYS requires explicit confirmation regardless of toggle
        must_confirm = True if permanent else self.guard.config.settings.confirm_destructive
        if not self.guard.request_confirmation(req, setting_flag=must_confirm):
            return {"ok": False, "cancelled": True, "error": "Deletion cancelled by user."}

        try:
            if permanent:
                if target.is_dir():
                    shutil.rmtree(target)
                else:
                    target.unlink()
                self.guard.audit("delete_permanent", str(target), "success")
                return {"ok": True, "deleted": str(target), "mode": "permanent"}
            else:
                send2trash(str(target))
                self.guard.audit("delete_recycle_bin", str(target), "success")
                return {"ok": True, "deleted": str(target), "mode": "recycle_bin"}
        except Exception as exc:
            return {"ok": False, "error": f"Delete failed: {exc}"}

    def move_matching_files(
        self,
        source_dir: str,
        destination_dir: str,
        extension: str = "",
        name_contains: str = "",
    ) -> dict[str, Any]:
        """Bulk-move matching files after showing a summary and getting explicit user confirmation."""
        try:
            src_root = self.guard.resolve_user_path(source_dir)
            dst_root = self.guard.resolve_user_path(destination_dir)
        except (PermissionErrorBlocked, ValueError) as exc:
            return {"ok": False, "error": str(exc)}

        if not src_root.is_dir():
            return {"ok": False, "error": f"Source is not a directory: {src_root}"}

        ext = (extension or "").strip().lower()
        if ext and not ext.startswith("."):
            ext = "." + ext
        needle = (name_contains or "").strip().lower()

        candidates: list[Path] = []
        for item in src_root.iterdir():
            if not item.is_file():
                continue
            if ext and item.suffix.lower() != ext:
                continue
            if needle and needle not in item.name.lower():
                continue
            candidates.append(item)

        if not candidates:
            return {"ok": True, "moved_count": 0, "message": "No matching files found to move."}

        req = ConfirmationRequest(
            action="bulk_move",
            title=f"Move {len(candidates)} file(s)?",
            summary=f"Move {len(candidates)} matching file(s) from '{src_root}' to '{dst_root}'.",
            details=[f"{p.name} -> {dst_root / p.name}" for p in candidates[:25]],
            risk_level="medium",
        )
        if not self.guard.request_confirmation(
            req, setting_flag=self.guard.config.settings.confirm_bulk_operations
        ):
            return {"ok": False, "cancelled": True, "error": "Bulk move cancelled by user."}

        dst_root.mkdir(parents=True, exist_ok=True)
        moved: list[str] = []
        skipped: list[str] = []
        for item in candidates:
            target = dst_root / item.name
            if target.exists():
                skipped.append(f"{item.name} (already exists in destination)")
                continue
            try:
                shutil.move(str(item), str(target))
                moved.append(item.name)
            except OSError as exc:
                skipped.append(f"{item.name} ({exc})")

        self.guard.audit("bulk_move", f"{src_root} -> {dst_root}", "success", f"Moved {len(moved)} files")
        return {
            "ok": True,
            "moved_count": len(moved),
            "moved_files": moved[:30],
            "skipped": skipped[:20],
        }

    def organize_directory(self, directory: str, execute: bool = False) -> dict[str, Any]:
        """Categorize loose files in a folder (e.g. Downloads/Desktop). Confirms before moving."""
        try:
            root = self.guard.resolve_user_path(directory)
        except (PermissionErrorBlocked, ValueError) as exc:
            return {"ok": False, "error": str(exc)}

        if not root.is_dir():
            return {"ok": False, "error": f"Not a directory: {root}"}

        plan: list[tuple[Path, str, Path]] = []
        category_counts: dict[str, int] = defaultdict(int)

        for item in root.iterdir():
            if not item.is_file():
                continue
            ext = item.suffix.lower()
            category = "Other"
            for cat, exts in ORGANIZE_CATEGORIES.items():
                if ext in exts:
                    category = cat
                    break
            dest = root / category / item.name
            plan.append((item, category, dest))
            category_counts[category] += 1

        if not plan:
            return {"ok": True, "total_files": 0, "message": f"'{root.name}' has no loose files to organize."}

        if not execute:
            return {
                "ok": True,
                "preview_only": True,
                "directory": str(root),
                "total_files": len(plan),
                "summary_by_category": dict(category_counts),
                "sample_moves": [f"{src.name} -> {cat}/{src.name}" for src, cat, _ in plan[:20]],
            }

        req = ConfirmationRequest(
            action="organize_directory",
            title=f"Organize {len(plan)} files in {root.name}?",
            summary=(
                f"Move {len(plan)} loose files in '{root}' into category subfolders: "
                + ", ".join(f"{k} ({v})" for k, v in category_counts.items())
            ),
            details=[f"{src.name} -> {cat}/{src.name}" for src, cat, _ in plan[:25]],
            risk_level="medium",
        )
        if not self.guard.request_confirmation(
            req, setting_flag=self.guard.config.settings.confirm_bulk_operations
        ):
            return {"ok": False, "cancelled": True, "error": "Folder organization cancelled by user."}

        moved = 0
        skipped: list[str] = []
        for src, _, dest in plan:
            dest.parent.mkdir(parents=True, exist_ok=True)
            if dest.exists():
                skipped.append(f"{src.name} (conflict in {dest.parent.name})")
                continue
            try:
                shutil.move(str(src), str(dest))
                moved += 1
            except OSError as exc:
                skipped.append(f"{src.name} ({exc})")

        self.guard.audit("organize_directory", str(root), "success", f"Organized {moved} files")
        return {
            "ok": True,
            "directory": str(root),
            "moved_count": moved,
            "summary_by_category": dict(category_counts),
            "skipped": skipped[:20],
        }

    def find_duplicates(self, directory: str, max_groups: int = 25) -> dict[str, Any]:
        """Find duplicate files efficiently by grouping size first, then SHA-256 hashing."""
        try:
            root = self.guard.resolve_user_path(directory)
        except (PermissionErrorBlocked, ValueError) as exc:
            return {"ok": False, "error": str(exc)}

        if not root.is_dir():
            return {"ok": False, "error": f"Not a directory: {root}"}

        by_size: dict[int, list[Path]] = defaultdict(list)
        scanned = 0
        for item in root.rglob("*"):
            if scanned >= 6000:
                break
            if not item.is_file() or self.guard.is_sensitive_or_system_path(item):
                continue
            try:
                sz = item.stat().st_size
                if sz > 0:
                    by_size[sz].append(item)
                scanned += 1
            except OSError:
                continue

        duplicates: list[dict[str, Any]] = []
        wasted_bytes = 0
        for sz, paths in by_size.items():
            if len(paths) < 2:
                continue
            by_hash: dict[str, list[Path]] = defaultdict(list)
            for p in paths:
                try:
                    by_hash[_file_sha256(p)].append(p)
                except OSError:
                    continue
            for digest, dup_paths in by_hash.items():
                if len(dup_paths) > 1:
                    wasted_bytes += sz * (len(dup_paths) - 1)
                    duplicates.append(
                        {
                            "size_human": _human_size(sz),
                            "sha256_short": digest[:12],
                            "files": [str(p) for p in dup_paths],
                        }
                    )
                    if len(duplicates) >= max_groups:
                        break
            if len(duplicates) >= max_groups:
                break

        return {
            "ok": True,
            "directory": str(root),
            "scanned_files": scanned,
            "duplicate_groups": len(duplicates),
            "reclaimable_space": _human_size(wasted_bytes),
            "groups": duplicates,
        }

    def read_document(self, path: str, max_chars: int = 8000, audit_log: bool = True) -> dict[str, Any]:
        """Read supported text, PDF, or DOCX files within allowed directories."""
        try:
            target = self.guard.resolve_user_path(path)
        except (PermissionErrorBlocked, ValueError) as exc:
            return {"ok": False, "error": str(exc)}

        if not target.exists() or not target.is_file():
            return {"ok": False, "error": f"File not found: {target}"}

        ext = target.suffix.lower()
        content = ""
        try:
            if ext in TEXT_EXTENSIONS or ext == "":
                content = target.read_text(encoding="utf-8", errors="replace")[:max_chars]
            elif ext == ".pdf":
                from pypdf import PdfReader

                reader = PdfReader(str(target))
                chunks: list[str] = []
                total = 0
                for page in reader.pages[:15]:
                    txt = page.extract_text() or ""
                    chunks.append(txt)
                    total += len(txt)
                    if total >= max_chars:
                        break
                content = "\n".join(chunks)[:max_chars]
            elif ext == ".docx":
                from docx import Document

                doc = Document(str(target))
                content = "\n".join(p.text for p in doc.paragraphs)[:max_chars]
            else:
                return {"ok": False, "error": f"Unsupported document format '{ext}'."}
        except Exception as exc:
            return {"ok": False, "error": f"Failed to read '{target.name}': {exc}"}

        if audit_log:
            self.guard.audit("read_document", str(target), "success")

        return {
            "ok": True,
            "path": str(target),
            "name": target.name,
            "chars": len(content),
            "content": content,
        }
