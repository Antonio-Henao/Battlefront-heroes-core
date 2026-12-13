# Contributing to Battlefront Heroes Core

Thank you for helping preserve **Battlefront Heroes** as an open-source community project!

## Strict Rules (Non-Negotiable)

1. **Zero Copyrighted Material:**
   - Never commit `.swf`, `.pkg`, `.cfg`, `.air`, `.apk`, `.exe`, images, sprites, audio, fonts, or decompiled proprietary ActionScript (`.as`, `.abc`, `.pcode`).
   - All contributions must be clean-room implementations written in original code.
   - Pull requests containing copyrighted files or decompiled client code will be closed immediately.

2. **No Secrets or Personal Data:**
   - Never commit `.env` files, credentials, private server IPs, domains, tokens, or personal absolute file paths (e.g., `/home/<user>/...` or `C:\Users\<user>\...`).
   - Use relative paths or environment variables documented in `.env.example`.

3. **Localhost Preservation Focus:**
   - Keep the emulator self-contained and easy to run locally on `127.0.0.1` without proprietary infrastructure.

## Development Workflow

1. Fork the repository and create a feature branch (`git checkout -b fix/my-change`).
2. Keep changes minimal, readable, and focused on a single issue.
3. Run the local verification suite before opening a PR:
   ```bash
   ./scripts/qa_check.sh
   ```
4. Open a Pull Request describing:
   - What problem your change solves.
   - How you tested it.
   - Confirmation that no copyrighted assets or secrets are included.

## License

By contributing to this repository, you agree that your contributions will be licensed under the **GNU General Public License v3.0** (`LICENSE`).
