# icloudpd Web UI

A Docker-based web interface for running and monitoring [icloudpd](https://github.com/icloud-photos-downloader/icloud_photos_downloader). The interface provides iCloud authentication, two-factor authentication, photo sync controls, Telegram alerts, live process output, and persistent settings.

> [!WARNING]
> The application is designed to handle credentials securely, but it has no built-in authentication for the Web UI. This warning does not indicate an encryption or credential-storage flaw; the concern is that any user who can reach the Web UI can access its settings and controls. Do not expose port `8080` directly to the internet or an untrusted network. When remote access is required, place the Web UI behind an authenticated reverse proxy or access-control service, such as Authelia, Authentik, Cloudflare Access, or a VPN.

## Features

- View iCloud authentication and photo-sync status
- Persist authentication status across container restarts
- Run authentication checks and Telegram alerts while the browser is closed
- Start authentication checks and submit 2FA codes
- Start, dry-run, or stop photo synchronization
- Monitor iCloud continuously with a configurable watch interval
- Stop incremental runs after a configured number of already-synced files
- Resume synchronization automatically after a container restart
- Store downloaded photos on a host folder
- Detect a Telegram chat ID automatically
- View live process output
- Persist credentials and application settings securely

## Requirements

- Docker Desktop or Docker Engine
- Docker Compose
- An Apple ID with iCloud Photos
- Network access to iCloud

## Quick start

No repository download or source build is required.

### Linux and macOS

1. Download the Compose example:

   ```bash
   curl -O https://raw.githubusercontent.com/stuart-thomas-tqd/icloudpd-webui/main/docker-compose.example.yml
   ```

2. Rename the downloaded file to `docker-compose.yml`:

   ```bash
   mv docker-compose.example.yml docker-compose.yml
   ```

3. Open `docker-compose.yml` and change the left side of this mount:

   ```yaml
   - /home/username/Pictures/iCloudPD:/data/icloud
   ```

   Replace `/home/username/Pictures/iCloudPD` with the folder where photos should be backed up.

4. Start the application. Docker will download the published image automatically:

   ```bash
   docker compose up -d
   ```

### Windows PowerShell

1. Download the Compose example:

   ```powershell
   Invoke-WebRequest -Uri "https://raw.githubusercontent.com/stuart-thomas-tqd/icloudpd-webui/main/docker-compose.example.yml" -OutFile "docker-compose.example.yml"
   ```

2. Rename the downloaded file to `docker-compose.yml`:

   ```powershell
   Rename-Item docker-compose.example.yml docker-compose.yml
   ```

3. Open `docker-compose.yml` and change the left side of this mount:

   ```yaml
   - C:/Users/YourName/Pictures/iCloudPD:/data/icloud
   ```

   Replace `C:/Users/YourName/Pictures/iCloudPD` with the folder where photos should be backed up.

4. Start the application. Docker Desktop will download the published image automatically:

   ```powershell
   docker compose up -d
   ```

### Complete setup

1. Open <http://localhost:8080>.
2. Open **Settings** and configure:
   - Apple ID
   - Password
   - Incremental sync threshold and watch interval
   - Automatic sync resume after restart
   - Telegram settings, if desired
   - WebUI auth URL
3. Save the settings.
4. Return to the **Dashboard** and use **Run auth check**.
5. If iCloud asks for 2FA, enter the code in the 2FA field and submit it.

Docker will create the `icloud_config` volume for application settings and encryption keys. Downloaded photos are stored in the host folder selected in `docker-compose.yml`.

## Configure the photo backup location

The container stores photos at `/data/icloud`. The copied `docker-compose.yml` file maps that location to a folder on the host with this volume entry:

```yaml
volumes:
  - icloud_config:/config
  - /absolute/path/to/icloud/photos:/data/icloud
```

The left side is the host folder, and `/data/icloud` is the fixed location inside the container. Replace `/absolute/path/to/icloud/photos` with an existing or planned host folder.

### Linux example

```yaml
volumes:
  - icloud_config:/config
  - /mnt/storage/icloud-photos:/data/icloud
```

Create the host directory before starting if it is not created automatically:

```bash
mkdir -p /mnt/storage/icloud-photos
```

### Windows Docker Desktop example

Docker Desktop must have access to the selected drive or folder under **Settings > Resources > File Sharing**.

Alternatively, use a Windows path directly:

```yaml
volumes:
  - icloud_config:/config
  - C:/Users/YourName/Pictures/iCloudPD:/data/icloud
```

### Named Docker volume alternative

To keep photos in a Docker-managed volume instead of a host folder, replace the photo volume entry with:

```yaml
volumes:
  - icloud_config:/config
  - icloud_photos:/data/icloud
```

Then add it to the top-level volumes section:

```yaml
volumes:
  icloud_config:
  icloud_photos:
```

A bind mount is easier to inspect and back up because the photos are stored in a normal folder on the host.

After copying and editing the example, recreate the container:

```bash
docker compose up -d --force-recreate
```

## Application settings

Open **Settings** to configure the following values.

| Setting | Purpose |
| --- | --- |
| Apple ID | iCloud account name |
| Password | iCloud account password |
| Stop after already-synced files | Pass `--until-found` to icloudpd; `0` disables this limit |
| Wait between checks | Seconds passed to `--watch-with-interval`; defaults to `3600`, and `0` disables continuous watching |
| Automatically resume synchronization | Restart sync automatically when the container starts; disabled by default |
| Telegram bot token | Bot token from BotFather |
| Telegram chat ID | Destination chat or channel ID |
| WebUI auth URL | Public or local URL used in authentication alerts |
| Periodic reports | Send Telegram status reports at a configured interval |
| Notification timezone | IANA timezone used to schedule notifications; defaults to UTC |

The default watch interval is 3600 seconds, so synchronization checks run again every hour. Setting **Wait between checks** to `0` performs a one-time run instead. The **Stop after already-synced files** value limits incremental runs by stopping after the configured number of consecutive previously downloaded photos is found. These settings can be used together: icloudpd repeatedly runs, waits for the configured interval, and stops each check when the incremental threshold is reached.

Use **Send test notification** to verify the bot token and chat ID. Enable periodic reports and choose a 1-hour to 7-day interval to receive:

- The number of photos currently stored
- Current authentication state
- Current sync state

When authentication becomes invalid or requires renewal, the app sends an authentication-required alert. The alert is repeated only when the invalid state changes, avoiding repeated notifications for the same problem.

When the container is running, Telegram reports and authentication alerts are scheduled by the application background worker and do not require an open browser. Idle authentication is checked hourly. Telegram delivery is retried up to three times with bounded backoff. Missed report intervals are recalculated after restart rather than replayed. Notification delivery history is retained for 24 hours.

Leaving a password or bot-token field blank preserves the existing value. Credentials are written to the encrypted settings file inside the `icloud_config` volume.

Authentication status is stored across container restarts. A restart does not mark authentication as expired; successful sync startup counts as authenticated, while a failed authentication check or an authentication-required sync response changes the stored status to `auth_required`.

## Telegram chat detection

1. Create a Telegram bot with BotFather and copy its token.
2. Enter the token in **Settings**.
3. Open the bot in Telegram and send it `/start` or another message.
4. Click **Detect chat ID**.

The app queries recent Telegram updates and stores the most recent detected chat ID. Detection must be tested from outside Docker if Telegram API access is blocked by a network or firewall.

## Docker operations

Start and pull updates:

```bash
docker compose pull
docker compose up -d
```

Stop:

```bash
docker compose down
```

View logs:

```bash
docker compose logs -f icloudpd-webui
```

Restart:

```bash
docker compose restart icloudpd-webui
```

For source-development builds:

```bash
docker compose -f docker-compose.source.example.yml build --no-cache
docker compose -f docker-compose.source.example.yml up -d --force-recreate
```

## Published container

The GitHub Actions workflow in `.github/workflows/publish-container.yml` publishes the container to GitHub Container Registry when a `v*` version tag is pushed. It updates both `latest` and the matching version tag.

Pull requests from this repository publish test images through `.github/workflows/publish-beta-container.yml`. Each PR receives a rolling `beta-pr-<number>` tag and an immutable `beta-pr-<number>-<commitSHA>` tag.

Beta publishing is opt-in. Use the pull request template checkbox **Publish Beta: True**. Beta images publish only for same-repository pull requests.

The example Compose file uses:

```text
ghcr.io/stuart-thomas-tqd/icloudpd-webui:latest
```

## Configuration and data

- Application settings: `icloud_config:/config/settings.json`
- Encryption key: `icloud_config:/config/.secret.key`
- Downloaded photos: host bind mount selected for `/data/icloud`
- Web interface: <http://localhost:8080>

Back up both the configuration volume and the photo folder if they contain important data.

To copy the configuration volume for backup, stop the container first and use your normal Docker volume backup process.

## Development

The Python application uses FastAPI and Jinja2.

### Python unit and API tests

Install development dependencies:

```bash
python -m pip install -r requirements-dev.txt
python -m pytest
```

The API tests mock application and external-service behavior.

### Playwright UI tests

Install Node dependencies and Chromium:

```bash
npm install
npx playwright install chromium
npm run test:ui
```

The UI suite:

- Uses mocked API responses
- Runs against the local FastAPI server
- Checks page accessibility with Axe
- Performs desktop visual regression checks

Update visual baselines after an intentional UI change:

```bash
npm run test:ui:update
```

## Troubleshooting

### The page is unavailable

Check container status and logs:

```bash
docker compose ps
docker compose logs icloudpd-webui
```

Confirm port `8080` is not already used by another application.

### Authentication is not starting

Verify that Apple ID and password are saved in **Settings**, then run **Run auth check** again.

### Photos are not appearing

- Confirm the left side of the photo volume mount points to the intended folder.
- Confirm the folder is shared with Docker Desktop on Windows.
- The container data directory is fixed to `/data/icloud`; configure the host folder in `docker-compose.yml`.
- Check live output and container logs for iCloud or filesystem errors.

### Chat ID detection fails

- Send `/start` or another message to the bot first.
- Verify the bot token is correct.
- Wait for an update to arrive, then click **Detect chat ID** again.

### A previous 2FA prompt is not visible

Use **Run auth check** to restart authentication, then enter the code from Apple.
