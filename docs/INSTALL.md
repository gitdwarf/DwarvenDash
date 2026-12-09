# Installing DwarvenDash

## Requirements

- Linux with systemd or sysvinit (Slackware style `/etc/rc.d`).
- Python 3, standard library only for the dashboard itself.
- `python-pam` and `six` for the login helper (`six` is a dependency python-pam does not declare).
- `setfacl` (the `acl` package), to grant each user's config directory to the service account without loosening anyone's home directory.
- nginx.
- NVIDIA graphics cards are shown only when `nvidia-smi` is installed. Nothing else needs anything installed.

## Quick install (recommended)

```bash
sudo sh install.sh --domain <your.domain.com>
```

One pass, in this order: it checks the requirements, creates the `dwarvendash` group and the `dwarvendash-svc` service account (a dedicated account, deliberately not `nobody`, which would widen every other service that runs as it), installs the app into `/opt/dwarvendash`, installs the PAM file (`/etc/pam.d/dwarvendash`), installs and starts both services, and installs the nginx config. It detects systemd or sysvinit and writes the right service files for either. On sysvinit that is `/etc/rc.d/rc.dwarvendash` and `rc.dwarvendash-authcheck` (logs in `/var/log/dwarvendash.log` and `/var/log/dwarvendash-authcheck.log`), started at boot from `/etc/rc.d/rc.local`, inserted before any trailing `exit 0` so it runs.

Options, all optional:

- `--domain <name>`: a real virtual host for that name. Without it nginx still gets configured as a catch-all, reachable by IP or hostname. SSL detection runs either way.
- `--install-deps`: install `python-pam` and `six` with pip without asking.
- `--edit-nginx-conf`: add the missing `include /etc/nginx/conf.d/*.conf;` line without asking (see below).
- `--allow-selinux`: on an enforcing SELinux system (Fedora, RHEL, Rocky, Alma), turn on the one setting nginx needs, without asking (see SELinux below).

`sudo sh install.sh --help` lists every command. The installer also has `register`, `unregister`, `probe`, `provision`, `cleanup` and `version`, which are for apps and are covered in [APPS.md](APPS.md).

There is no `--user` flag. Removing everything is `sudo sh install.sh uninstall` (see Uninstalling). Letting someone sign in is one line, any time: `sudo usermod -aG dwarvendash <username>`, printed at the end of every run. Their own config is created automatically the first time they sign in.

### Requirements check

`python3`, `python-pam`, `setfacl` and `nginx` are all checked up front, so one run shows every missing item. If `python-pam` is missing the installer offers to install it and `six` with pip (`--break-system-packages` where the pip is new enough to insist, retried without it where the pip is too old to know the flag). It never installs `python3`, `setfacl` or `nginx`. With anything still missing you choose to continue anyway or cancel. With no terminal attached it cancels.

### Where the nginx config goes

Debian and Ubuntu keep sites in `/etc/nginx/sites-available/default`. Systems without `sites-available/` (Slackware, Arch, the nginx.org packages) get `/etc/nginx/conf.d/dwarvendash.conf`, and the installer says which it chose. The shared sign-in wall `/etc/nginx/dwarvendash-gate.conf` is copied either way, and the directories `/etc/nginx/dwarvendash-apps/` and `/etc/nginx/dwarvendash-ports/` are created.

What it does with a config already there:

- Empty, or identical to the stock Debian and Ubuntu default (whitespace aside): replaced. A copy of what was there is kept in `/etc/dwarvendash/original-default` first (once; a re-run never replaces it), for uninstall to put back.
- Identical to what this version would write: written again as is.
- Anything else (edited by you, or an older DwarvenDash layout, or a different `--domain`): it stops and asks. Overwrite (backed up first), install alongside as a separate file (`sites-available` systems only), or cancel and do it by hand. With no terminal it never overwrites: it installs alongside on a `sites-available` system and cancels on a `conf.d` one.
- An alongside file is not enabled, checked or reloaded. The installer prints the three steps to do that.

On a `conf.d` system the file only counts if `nginx.conf` loads that directory. Slackware's does not (it has a server block of its own and no `include`), so the installer checks for an `include /etc/nginx/conf.d/*.conf;` line inside the `http` block and, if it is missing, asks to add it (`--edit-nginx-conf` says yes in advance). It backs `nginx.conf` up first and puts it back exactly if `nginx -t` then fails. With no terminal and no flag it leaves the file alone and prints the line to add. Nothing else in `nginx.conf` is edited. App registration needs that include too (it writes `conf.d/dwarvendash-maps.conf`). Slackware's own server block stays and still answers requests DwarvenDash does not claim: remove it if you want only DwarvenDash. If nginx is not running (Fedora and RHEL leave it stopped after installing it) the reload cannot work, so the installer restarts it instead (`systemctl restart nginx`, `service nginx restart` or `rc.nginx restart`, whichever the system has) and says so. On systemd it also tells you when nginx is not enabled at boot (`sudo systemctl enable nginx`), because after a reboot the dashboard would be gone. Uninstall only reloads; it never starts a stopped nginx.

### SELinux (Fedora, RHEL, Rocky, Alma)

With SELinux enforcing (check: `getenforce`), nginx is not allowed to connect to DwarvenDash's local ports. Every page is then a `500 Internal Server Error`, and `/var/log/nginx/error.log` shows `connect() to 127.0.0.1:8091 failed (13: Permission denied)`: nginx asks the sign-in helper first on every request, and that connection is refused.

The installer checks for this. When SELinux is enforcing and `httpd_can_network_connect` is off, it explains and asks `Turn on httpd_can_network_connect now (system-wide, kept across reboots)? [Y/n]`, then runs `setsebool -P httpd_can_network_connect on`. `--allow-selinux` says yes in advance. With no terminal and no flag it changes nothing and prints the command. It touches nothing when SELinux is absent, permissive or disabled (Debian, Ubuntu, Slackware, Arch), or when the setting is already on.

This is a system-wide setting: it lets nginx connect to any local port, not only DwarvenDash's. The apps feature needs it anyway, since each app instance gets a port in the dynamic range (49152 to 65535). If you would rather not, label the two fixed ports instead (`semanage port -a -t http_port_t -p tcp 8090`, and 8091) and skip the apps. Uninstall turns the setting off again only when the installer was the one that turned it on.

### Running it again

Safe, and how you update. A re-run copies the app over `/opt/dwarvendash` (a file a newer version dropped is not deleted), rewrites the gate file, handles the nginx config as above, and restarts both services. Restarting the helper signs everyone out, because sessions live in its memory. No manual restart is needed after it.

### Uninstalling

```bash
sudo sh install.sh uninstall          # shows the plan, asks you to type 'uninstall'
sudo sh install.sh uninstall --yes    # no question
```

With no terminal and no `--yes` it prints the plan and changes nothing (exit 2). In order:

1. Takes every account out of the `dwarvendash` group. Someone whose primary group it is cannot be taken out this way and is reported.
2. Runs cleanup. Because nobody is in the group now, it removes every user's app instances, routing, ACLs and launcher buttons, the same way the dashboard's remove button does.
3. Stops and removes both services (systemd units, or the rc scripts and their `rc.local` lines and pidfiles).
4. Turns `httpd_can_network_connect` off again, only if the installer turned it on (SELinux systems).
5. Puts nginx back. On Debian and Ubuntu (`sites-available/default`) the default site is the copy the installer took of the original before it replaced it, put back exactly. If there is no such copy (nothing was there, or it was deleted since), a plain default site that serves the welcome page is written instead, over HTTPS as well, with the same certificate, if the DwarvenDash one was. A `conf.d` system just has the DwarvenDash file removed, and its own default in `nginx.conf` is untouched. The stock welcome page is written back if the web root has no index page. Every nginx file named `dwarvendash*` (the gate file, `dwarvendash-apps/`, `dwarvendash-ports/`, the maps, an alongside config and its `sites-enabled` link) is removed, and nginx is checked and reloaded. No copy of the DwarvenDash config is kept. A config you edited that still mentions DwarvenDash is left alone, and so are those files, so nginx is never left pointing at something missing.
6. Removes `/opt/dwarvendash`, `/etc/dwarvendash` (app policies and port maps, and the installer's own notes: the saved original default site and the SELinux marker), `/etc/pam.d/dwarvendash` and the two log files.
7. Deletes the `dwarvendash-svc` account and the `dwarvendash` group.

Never touched: home directories, each person's `~/.config/dwarvendash` (delete it by hand if you want it gone), the `include` line the installer may have added to `nginx.conf`, and fail2ban files you copied in.

### Ports

The dashboard listens on `127.0.0.1:8090` (`DWARVENDASH_HOST` and `DWARVENDASH_PORT` change it, and nginx's `upstream` must then be changed to match). The login helper listens on `127.0.0.1:8091`, fixed. Both are loopback only. Apps registered with `--prefix-mode own-port` need their own port open in the firewall.

## Manual install order

If you would rather do it by hand, or the installer's sysvinit path needs adjusting for your distro:

1. **Copy the app.**
   ```bash
   sudo mkdir -p /opt/dwarvendash
   sudo cp -r app/* /opt/dwarvendash/
   ```

2. **Install dependencies.** `python-pam` and `six` for the login helper, `acl` for granting per-user config access without loosening anyone's home directory permissions.
   ```bash
   pip install python-pam six --break-system-packages   # drop the flag on an old pip
   sudo apt install acl          # Debian/Ubuntu
   sudo dnf install acl          # RHEL/Fedora/Rocky/Alma
   sudo pacman -S acl            # Arch
   sudo emerge sys-apps/acl      # Gentoo
   sudo slackpkg install acl     # Slackware (usually already present)
   ```

3. **Create the login group, add yourself.**
   ```bash
   sudo groupadd dwarvendash
   sudo usermod -aG dwarvendash <your-username>
   ```

4. **Create the dedicated service account and add it to the group.** Deliberately not `nobody`, see the comment in `install.sh`'s `setup_service_account`.
   ```bash
   sudo useradd --system --no-create-home --shell /usr/sbin/nologin dwarvendash-svc
   sudo usermod -aG dwarvendash dwarvendash-svc
   ```

5. **Install the PAM service file.**
   ```bash
   sudo cp pam.d/dwarvendash /etc/pam.d/dwarvendash
   ```

6. **Per-user config: nothing to do.** Each user's `~/.config/dwarvendash/config.json` is created the first time they sign in (`authcheck.py` does this as root, right after a successful login, see `userprovision.py`). That includes the `setfacl` grants that let the service account reach their config through their home directory without changing its permission bits, for anyone added to the `dwarvendash` group at any time. Only worth doing by hand to seed a config before someone's first login:
   ```bash
   sudo setfacl -m g:dwarvendash:x /home/<username>
   sudo setfacl -m g:dwarvendash:x /home/<username>/.config
   sudo mkdir -p /home/<username>/.config/dwarvendash
   sudo cp app/config.json /home/<username>/.config/dwarvendash/config.json
   sudo chown <username>:dwarvendash /home/<username>/.config/dwarvendash \
       /home/<username>/.config/dwarvendash/config.json
   sudo chmod 2770 /home/<username>/.config/dwarvendash
   sudo chmod 0660 /home/<username>/.config/dwarvendash/config.json
   ```

7. **Install and start both services.** systemd is shown. On sysvinit, adapt the rc scripts that `install.sh` writes (`install_services_sysvinit`).
   ```bash
   sudo cp systemd/*.service /etc/systemd/system/
   sudo systemctl daemon-reload
   sudo systemctl enable --now dwarvendash
   sudo systemctl enable --now dwarvendash-authcheck
   ```

8. **Install the nginx config.** Use `nginx/dwarvendash-https.conf` if you already have certificates (any tool), `nginx/dwarvendash-http.conf` if not: SSL is an option, not a requirement. Replace every `__DOMAIN__` with your domain. In the HTTPS file also replace `__CERT_FULLCHAIN_PATH__` and `__CERT_KEY_PATH__`. With no domain use `server_name _;` and add `default_server` to both `listen 80` lines. The config includes the shared sign-in wall and the per-app directories, so those come first.
   ```bash
   sudo mkdir -p /etc/nginx/dwarvendash-apps /etc/nginx/dwarvendash-ports
   sudo cp nginx/dwarvendash-gate.conf /etc/nginx/
   sudo cp nginx/dwarvendash-http.conf /etc/nginx/sites-available/default   # or conf.d/dwarvendash.conf
   sudo nginx -t
   sudo systemctl reload nginx
   ```

9. **Edit your own config** at `~/.config/dwarvendash/config.json` for your launcher links. No restart needed, it is read fresh on every page load. DISK shows every disk the machine has mounted; to show fewer, use the Show list on the panel in Modify mode.

## Sessions and signing in

A browser is sent to a sign-in form at `/login` and gets a session cookie that lasts 24 hours. Set `DWARVENDASH_SESSION_HOURS` in the helper's service (`Environment=DWARVENDASH_SESSION_HOURS=8` in `dwarvendash-authcheck.service`, or the variable in its rc script) to change that, then restart the helper. Sessions live in the helper's memory: restarting it signs everyone out, and nothing is stored on disk.

## Updating an install that has a customised nginx config

Re-run the installer (above) and choose how it treats your config. By hand, the site config now `include`s the shared wall file and, at the end, `/etc/nginx/dwarvendash-ports/*.conf` (one server block for each app registered with `--prefix-mode own-port`). The nginx site config has new pieces (the `/login` and `/logout` locations, the deny rules, a second failed-login pattern), so copy the new template over yours, or add them by hand. An older customised config needs the `map` and `log_format` lines from `nginx/dwarvendash-http.conf` and `include /etc/nginx/dwarvendash-gate.conf;` (the gate file holds the two `access_log` lines). Each app's location file under `/etc/nginx/dwarvendash-apps/` is rewritten the next time that app is registered or provisioned for anyone (`dwarven-provision.py --app NAME ... --register-only --yes` is enough), and until then `nginx -t` reports an unknown `@auth_prompt`. Run `nginx -t` before the reload, then restart the helper (`dwarvendash-authcheck`) and the dashboard.

## fail2ban (optional, recommended if the site is reachable from outside)

DwarvenDash does not rate-limit logins itself: that is fail2ban's job, and a firewall ban is a better answer than a delay inside the app. What DwarvenDash gives it is an exact log. The stock nginx config writes `/var/log/nginx/dwarvendash-authfail.log`, with one line for each failed sign-in and nothing else: a wrong password on the login form (a 401 on `POST /login`), or HTTP Basic credentials from a script or DAV client that were presented and refused. A request without credentials (a browser's first visit, before the form) is not in it, neither is a 401 that an app returns for itself, and neither is a browser request carrying an `Authorization` header (that header is the app's own login, never a system password), so nobody is banned for any of those.

```bash
sudo cp fail2ban/dwarvendash.conf       /etc/fail2ban/filter.d/dwarvendash.conf
sudo cp fail2ban/dwarvendash.jail.local /etc/fail2ban/jail.d/dwarvendash.local
sudo fail2ban-client reload
```

The jail bans an address for an hour after five failures in ten minutes; edit `maxretry`, `findtime` and `bantime` in the jail file. Check the filter any time with `fail2ban-regex /var/log/nginx/dwarvendash-authfail.log /etc/fail2ban/filter.d/dwarvendash.conf`.

Two things to know. If nginx sits behind another proxy, the address it logs is the proxy's, so set up nginx's `realip` module first, or the ban lands on the proxy. And this covers logins through nginx. A local account that talks to the helper on `127.0.0.1:8091` directly never passes nginx and is not in the log, but that is no easier than guessing someone's password with `su`.

nginx opens the log file when it loads its config, so it exists as soon as nginx has been reloaded with the stock config.
