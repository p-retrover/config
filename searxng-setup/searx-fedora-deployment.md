# SearXNG — Local Fedora Deployment

## 1. Overview

SearXNG is deployed locally on Fedora using rootless Podman and `podman-compose`.

It provides a self-hosted metasearch engine that aggregates results from multiple search engines without maintaining its own web index.

| Property | Configuration |
|---|---|
| Application | SearXNG |
| Deployment | Podman Compose |
| Container name | `searxng` |
| Image | `docker.io/searxng/searxng:latest` |
| Version observed | `2026.12.1-21ec6283b` |
| Host OS | Fedora 45 |
| Container port | `8080` |
| Host port | `8888` |
| Access | `http://localhost:8888` |
| Container runtime | Rootless Podman |
| Compose provider | `podman-compose` |
| SELinux | Enforcing |

The deployment is intentionally restricted to localhost. It is not exposed to the LAN or public internet.

## 2. Directory structure

Deployment directory:

```text
~/services/searxng/
├── .env
├── compose.yaml
├── config/
│   └── settings.yml
└── data/
```

| Path | Purpose |
|---|---|
| `.env` | Environment variables and application secret |
| `compose.yaml` | Container deployment definition |
| `config/settings.yml` | SearXNG application configuration |
| `data/` | Persistent cache directory |

The `.env` file contains a generated secret and has restrictive permissions (`600`). Never commit it to Git.

## 3. Container configuration

The current `compose.yaml`:

```yaml
name: searxng

services:
  searxng:
    image: docker.io/searxng/searxng:latest
    container_name: searxng
    restart: unless-stopped

    ports:
      - "127.0.0.1:8888:8080"

    env_file:
      - .env

    environment:
      SEARXNG_LIMITER: "false"
      SEARXNG_IMAGE_PROXY: "true"

    volumes:
      - ./config:/etc/searxng:Z
      - ./data:/var/cache/searxng:Z
```

### Important configuration decisions

- **Localhost binding:** `127.0.0.1:8888` prevents direct access from other machines.
- **Rootless Podman:** runs the container without requiring a rootful container daemon.
- **SELinux `:Z`:** applies private container labels to the mounted directories.
- **Image proxy:** enabled for proxied image retrieval.
- **Limiter:** disabled for this private local instance. Reconsider this before making the instance public.
- **Restart policy:** `unless-stopped` restarts the container after runtime or host restarts, subject to the container being started and the user session/runtime being available.

## 4. Environment configuration

The `.env` file contains:

```dotenv
SEARXNG_SECRET=<generated-random-secret>
```

The secret was generated using:

```bash
openssl rand -hex 32
```

File permissions:

```bash
chmod 600 .env
```

Do not replace the generated secret with a publicly shared value. The literal `change-this-secret` in `settings.yml` is a placeholder; the environment-provided secret is intended to override it.

## 5. SearXNG settings

Current `config/settings.yml`:

```yaml
use_default_settings: true

general:
  debug: false
  instance_name: "SearXNG - Personal"
  contact_url: "https://github.com/searxng/searxng/issues"

search:
  safe_search: 0
  formats:
    - html
    - json

server:
  secret_key: "change-this-secret"
  limiter: false
  image_proxy: true
  public_instance: false
```

### Settings notes

- `use_default_settings: true` retains SearXNG's default engine configuration.
- `general.contact_url` supplies the contact URL required by certain engines, including Wikipedia, Wikidata and OpenStreetMap.
- JSON output is enabled for API-style queries.
- Safe Search is disabled (`0`).
- The instance is configured for private use.

## 6. Installation and deployment

Podman and its Compose provider were already installed. The standalone `podman-compose` command was installed separately to avoid relying on the inactive rootless Podman API socket.

Check versions:

```bash
podman --version
podman-compose --version
```

Start the deployment:

```bash
cd ~/services/searxng
podman-compose up -d
```

Check container status:

```bash
podman ps
podman-compose ps
```

View logs:

```bash
podman-compose logs --tail=80
```

Follow logs continuously:

```bash
podman-compose logs -f
```

Restart:

```bash
podman-compose restart
```

Stop:

```bash
podman-compose down
```

Update the image:

```bash
podman-compose pull
podman-compose up -d
```

Note: the image currently uses the `latest` tag. Consider pinning a specific version before a long-term or VPS deployment.

## 7. Verification

### Check the local endpoint

```bash
curl -I http://localhost:8888
```

### Test JSON search

```bash
curl -sG 'http://localhost:8888/search' \
  --data-urlencode 'q=Fedora Linux' \
  --data-urlencode 'format=json' \
  | python -m json.tool
```

The JSON response contains fields such as:

- `results`
- `answers`
- `infoboxes`
- `suggestions`
- `unresponsive_engines`

### Check container health

```bash
podman inspect searxng \
  --format 'Status={{.State.Status}} RestartCount={{.RestartCount}}'
```

### Check port mapping

```bash
podman port searxng
```

Expected host binding:

```text
127.0.0.1:8888
```

## 8. Troubleshooting notes

### YAML parsing errors

A malformed `settings.yml` caused the initial worker startup to fail.

Inspect line numbers:

```bash
nl -ba config/settings.yml
```

Validate indentation and quotation marks. YAML indentation is significant.

### Upstream engine timeouts

Initial searches reported timeouts for DuckDuckGo, Google CSE and Wikidata.

Diagnostics established:

- Container DNS resolution worked.
- HTTPS requests from the Fedora host worked.
- HTTPS requests from inside the container worked.
- Requests using SearXNG's own `curl_cffi` library also returned HTTP 200 for the tested upstream hosts.

These tests established basic connectivity, not guaranteed success for every search query. The SearXNG web interface was subsequently confirmed to return search results.

### Optional engine-loading errors

Initial logs also reported failures to register Ahmia and Torch. These are separate from the core container startup and should be investigated only if those engines are needed.

## 9. Port and service isolation

An existing Stirling PDF installation runs independently as a standalone Java systemd service on port `8080`.

SearXNG uses:

```text
Host:      127.0.0.1:8888
Container: 8080
```

These are separate services. Do not modify or stop the Stirling PDF service when managing SearXNG.

## 10. Security and exposure

Current security boundaries:

- Rootless container execution.
- Localhost-only port binding.
- SELinux enforcing.
- Private environment file with restrictive permissions.
- No reverse proxy or public listener configured.

Do not change the port binding to `0.0.0.0` without first deciding how remote access will be secured.

For future remote access, consider Tailscale or a properly configured reverse proxy with authentication and HTTPS.

## 11. Automatic startup (systemd user service)

SearXNG is managed by a systemd user service:

```text
~/.config/systemd/user/searxng.service
```

Unit file:

```ini
[Unit]
Description=SearXNG (Podman Compose)

[Service]
Type=oneshot
RemainAfterExit=yes
WorkingDirectory=%h/services/searxng

ExecStart=/usr/bin/podman-compose -f %h/services/searxng/compose.yaml up -d
ExecStop=/usr/bin/podman-compose -f %h/services/searxng/compose.yaml down

[Install]
WantedBy=default.target
```

The service is enabled and was successfully started with:

```bash
systemctl --user daemon-reload
systemctl --user enable --now searxng.service
```

### Startup behavior

- Starts when the user's systemd manager starts at login.
- Does not start before user login because systemd lingering is disabled (`Linger=no`).
- Runs `podman-compose up -d`; the Compose command exits after starting the container.
- `RemainAfterExit=yes` therefore makes `active (exited)` the expected systemd state.
- `ExecStop` runs `podman-compose down` when the service is explicitly stopped through systemd.

### Service management

```bash
# Status
systemctl --user status searxng.service

# Start / stop / restart
systemctl --user start searxng.service
systemctl --user stop searxng.service
systemctl --user restart searxng.service

# Enable or disable login startup
systemctl --user enable searxng.service
systemctl --user disable searxng.service

# Reload unit definitions after editing the unit
systemctl --user daemon-reload
```

Container logs remain available through Compose:

```bash
podman-compose -f ~/services/searxng/compose.yaml logs -f
```

### Verified result

On 2026-12-03:

- Unit was loaded and enabled.
- Unit reached `active (exited)` with `status=0/SUCCESS`.
- Container `searxng` was running.
- `http://localhost:8888` returned HTTP `200 OK`.

The service has been verified in the current logged-in session. A reboot and logout/login lifecycle test has not yet been documented.

## 12. Firefox integration

SearXNG can be added as a custom Firefox search engine.

1. Open `http://localhost:8888` in Firefox.
2. Open Firefox Settings → Search → Search Shortcuts.
3. Add a custom search engine with:

| Field | Value |
|---|---|
| Name | `SearXNG` |
| Search URL | `http://localhost:8888/search?q={searchTerms}` |
| Keyword (optional) | `sx` |

4. Select **SearXNG** under **Default Search Engine**.

Firefox uses the `{searchTerms}` placeholder in the search URL template. Do not use `%s`.

This works only when SearXNG is running on the same Fedora machine. The current localhost-only deployment is not reachable from Windows or Android.

## 13. Search engine configuration

SearXNG includes integrations for many upstream search engines. Their availability and reliability depend on each provider; enabling an engine does not guarantee that it will return results.

### Per-user preferences

Open:

```text
http://localhost:8888/preferences
```

In the **Engines** section, enable or disable available engines and save the preferences. This is the simplest way to customize the engines used by the current browser/user.

### Instance-wide defaults (optional)

To override default engine settings for all users, add engine overrides under the top-level `engines:` key in `config/settings.yml`, while retaining:

```yaml
use_default_settings: true
```

Example only (confirm that each engine name exists in the installed SearXNG version):

```yaml
engines:
  - name: google
    disabled: false

  - name: bing
    disabled: false

  - name: brave
    disabled: false
```

After editing the configuration, restart SearXNG:

```bash
systemctl --user restart searxng.service
```

Do not add an engine solely because it appears in an example. Check the installed version's engine list and any provider/API requirements first. Some providers may rate-limit requests, present CAPTCHA challenges, or require API credentials.

## 14. Pending work

- [ ] Test systemd startup after a Fedora reboot and after logging out/in.
- [ ] Decide whether to use Tailscale for access from other devices.
- [ ] Pin a tested SearXNG image version.
- [ ] Document backup and restore procedures.
- [ ] Evaluate VPS migration when local deployment is stable.

## 15. Future VPS migration

The deployment is kept in a portable Compose-based structure to simplify migration.

The important items to preserve are:

- `compose.yaml`
- `config/settings.yml`
- `.env` (keep the secret private)
- Any required persistent data

On a VPS, review the network binding, limiter configuration, reverse proxy, HTTPS, authentication and firewall rules before making the service accessible externally.

---

**Current status (2026-12-03):** Local SearXNG deployment is operational and returning search results. The systemd user service is enabled and has been verified in the current session. Firefox integration instructions are documented. Remote access has not been configured.
