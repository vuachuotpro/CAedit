# CAedit Project Rules / Quy tắc dự án CAedit

## GitHub, Documentation & Release Rules (English - Tiếng Việt)

1. **No Em-Dash / En-Dash (Không dùng gạch dài):**
   - Never use long dashes (em-dash `U+2014` or en-dash `U+2013`) in `README.md`, release notes, GitHub descriptions, or project documentation.
   - Use short hyphens (`-`), colons (`:`), commas (`,`), or parentheses `(...)` instead.

2. **Bilingual Documentation (Song ngữ Anh - Việt):**
   - Keep `README.md`, GitHub release notes, and public project documentation bilingual in both **English** and **Tiếng Việt** (`[English](#english) | [Tiếng Việt](#tiếng-việt)`).

3. **Standard Release Naming (Chuẩn đặt tên bản Release):**
   - Use the unified release title format:
     `CAedit vX.Y.Z: AI Auto-Editor for CapCut Desktop`
   - Current release standard (`v2.1.0`):
     `CAedit v2.1.0: AI Auto-Editor for CapCut Desktop`

4. **Workspace Boundary (Ranh giới thư mục):**
   - Keep all CAedit source code inside `CAedit/`. Never modify the sibling `MiniScreenCableTime/` directory.
   - Shared runtime data, models, fonts, LUTs, and theme packs live in `~/Documents/CAedit_Data/`.
