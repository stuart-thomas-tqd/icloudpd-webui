# icloudpd Web UI

A Docker-based web interface for running and monitoring [icloudpd](https://github.com/icloud-photos-downloader/icloud_photos_downloader). The interface provides iCloud authentication, two-factor authentication, photo sync controls, Telegram alerts, live process output, and persistent settings.

## Features

- View iCloud authentication and photo-sync status
- Start authentication checks and submit 2FA codes
- Start, dry-run, or stop photo synchronization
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

1. Download `docker-compose.example.yml` from the repository.
2. Copy it to `docker-compose.yml`:

   ```bash
   cp docker-compose.example.yml docker-compose.yml
   ```

   On Windows PowerShell:

   ```powershell
   Copy-Item docker-compose.example.yml docker-compose.yml
   ```

3. Replace `OWNER` in the `image` value with the GitHub repository owner, for example:

   ```yaml
   image: ghcr.io/example-user/icloudpd-webui:latest
   ```

4. Replace `/absolute/path/to/icloud/photos` in the first half of the photo volume entry with the folder where photos should be downloaded.
5. Start the published container:

   ```bash
   docker compose pull
   docker compose up -d
   ```

6. Open <http://localhost:8080>.
7. Open **Settings** and configure:
   - Apple ID
   - Password
   - Telegram settings, if desired
   - WebUI auth URL
8. Save the settings.
9. Return to the **Dashboard** and use **Run auth check**.
10. If iCloud asks for 2FA, enter the code in the 2FA field and submit it.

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
| Telegram bot token | Bot token from BotFather |
| Telegram chat ID | Destination chat or channel ID |
| WebUI auth URL | Public or local URL used in authentication alerts |

Leaving a password or bot-token field blank preserves the existing value. Credentials are written to the encrypted settings file inside the `icloud_config` volume.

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

The GitHub Actions workflow in `.github/workflows/publish-container.yml` publishes the container to GitHub Container Registry on pushes to `main`, version tags, and manual runs.

The package is published as:

```text
ghcr.io/<github-repository-owner>/icloudpd-webui
```

For the `latest` tag, replace `<github-repository-owner>` in `docker-compose.example.yml` with the owner of this GitHub repository.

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
