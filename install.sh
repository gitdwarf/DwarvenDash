#!/bin/sh
# DwarvenDash installer.
# POSIX sh, not bash-specific, no systemd assumed anywhere.
#
# Mantra #1: one script, one job, each step is its own function.
# Mantra #2: every destructive step checks state first, nothing blind.
# Mantra #5: init-system detection happens once, everything downstream
# just asks "systemd or not" rather than re-detecting.

set -eu

SCRIPT_DIR=$(cd "$(dirname "$0")" && pwd)
INSTALL_DIR="/opt/dwarvendash"
# The web root the stock nginx welcome page lives in; the tests point this at a fake tree.
WWW_DIR="${DWARVENDASH_WWW_DIR:-/var/www/html}"
# Prefix for the system paths uninstall removes (/etc, /opt, /var); empty on a real machine, a fake root in the tests.
ROOT_DIR="${DWARVENDASH_ROOT:-}"
GROUP_NAME="dwarvendash"
SERVICE_ACCOUNT="dwarvendash-svc"
# Debian and Ubuntu keep nginx in /etc/nginx; the tests point this at a fake tree.
NGINX_DIR="${DWARVENDASH_NGINX_DIR:-/etc/nginx}"
# Set by --install-deps and --edit-nginx-conf: do these without asking, for installs with no terminal.
INSTALL_DEPS=0
EDIT_NGINX_CONF=0
# Set by --allow-selinux: let nginx reach DwarvenDash on an SELinux system without asking.
ALLOW_SELINUX=0
# Where the installer keeps what it needs to put back on uninstall (removed with the rest of /etc/dwarvendash).
STATE_DIR="${ROOT_DIR}/etc/dwarvendash"
SELINUX_BOOL="httpd_can_network_connect"

LAST_STEP="starting"
EXPLAINED=0

log() {
    LAST_STEP="$1"
    echo "==> $1" >&2
}

# Under set -e any command that fails ends the script. A stop the script chose, with its own explanation,
# goes through stop(); anything else that ends it is reported here, with the step it was on, so it is
# never a silent abort.
finish() {
    status=$?
    if [ "${status}" -ne 0 ] && [ "${EXPLAINED}" -ne 1 ]; then
        echo "" >&2
        echo "install.sh stopped unexpectedly (exit ${status}) after: ${LAST_STEP}" >&2
        echo "A command failed and nothing explained why. To see which one:" >&2
        echo "    sudo sh -x $0 2>&1 | tail -30" >&2
    fi
}
trap finish EXIT

stop() {
    EXPLAINED=1
    exit "$1"
}

require_root() {
    if [ "$(id -u)" -ne 0 ]; then
        echo "This needs to run as root (it writes to /opt, /etc/nginx, /etc/pam.d, /etc/systemd or /etc/rc.d)." >&2
        echo "Try: sudo sh install.sh" >&2
        stop 1
    fi
}

detect_init() {
    if [ -d /run/systemd/system ]; then
        echo "systemd"
    else
        echo "sysvinit"
    fi
}

install_app_files() {
    log "Installing app files to ${INSTALL_DIR}"
    mkdir -p "${INSTALL_DIR}"
    cp -r "${SCRIPT_DIR}/app/"* "${INSTALL_DIR}/"
}

# One job: say whether python can import pam, keeping what it said when it cannot. The assignment is the last
# command, so under set -e the failure is this function's return value and the caller decides what it means
# (a bare failing $(...) assignment would end the whole script silently).
pam_imports() {
    PAM_IMPORT_ERROR=$(python3 -c "import pam" 2>&1)
}

# One job: install python-pam and six (the dependency it forgets to declare) with pip. Offered, never silent:
# --install-deps says yes in advance, otherwise a terminal is asked. Returns 0 only when pip ran and succeeded.
offer_python_deps() {
    if ! python3 -m pip --version >/dev/null 2>&1; then
        log "pip is not available for python3, so python-pam cannot be installed from here."
        return 1
    fi
    if [ "${INSTALL_DEPS}" != "1" ]; then
        [ -t 0 ] || return 1
        printf "Install python-pam and six with pip now? [y/N]: " >&2
        read -r ANSWER
        case "${ANSWER}" in
            y|Y) ;;
            *) return 1 ;;
        esac
    fi
    log "Installing python-pam and six with pip"
    # Newer pip refuses system-wide installs without --break-system-packages, older pip does not know the flag.
    python3 -m pip install python-pam six --break-system-packages \
        || python3 -m pip install python-pam six
}

# One job: is nginx installed. Root's PATH does not always include sbin, where nginx usually is.
have_nginx() {
    command -v nginx >/dev/null 2>&1 || [ -x /usr/sbin/nginx ] || [ -x /usr/local/sbin/nginx ]
}

check_prerequisites() {
    MISSING=""

    log "Checking for python3"
    if ! command -v python3 >/dev/null 2>&1; then
        MISSING="${MISSING}
- python3: not found. Every DwarvenDash process is Python, nothing
  here runs at all without it."
    fi

    log "Checking for python-pam"
    PAM_OK=1
    pam_imports || PAM_OK=0
    if [ "${PAM_OK}" = "0" ] && command -v python3 >/dev/null 2>&1 && offer_python_deps; then
        PAM_OK=1
        pam_imports || PAM_OK=0
    fi
    if [ "${PAM_OK}" = "0" ]; then
        MISSING="${MISSING}
- python-pam: import failed. authcheck.py's login check needs this.
  Actual error was:
    $(echo "${PAM_IMPORT_ERROR}" | tail -1)
  If python-pam itself is already installed (check: pip show python-pam)
  but this still fails, it's very likely a transitive dependency the
  package needs but doesn't declare, 'six' is a known one on newer
  Python versions where nothing else happens to pull it in first.
  This installer can do it for you: re-run it with --install-deps, or
  by hand:
    pip install python-pam six --break-system-packages"
    fi

    log "Checking for setfacl"
    if ! command -v setfacl >/dev/null 2>&1; then
        MISSING="${MISSING}
- setfacl: not found. authcheck.py needs this to grant per-user config
  access on first login, without it that'll fail confusingly later
  rather than clearly now. Install the 'acl' package for your distro:
    apt install acl        # Debian/Ubuntu
    dnf install acl        # RHEL/Fedora/Rocky/Alma
    pacman -S acl          # Arch
    emerge sys-apps/acl    # Gentoo
    slackpkg install acl   # Slackware (usually already present)"
    fi

    log "Checking for nginx"
    if ! have_nginx; then
        MISSING="${MISSING}
- nginx: not found. It is the web server in front of everything: without it
  there is nothing to reach the dashboard with, whatever else is installed.
    apt install nginx      # Debian/Ubuntu
    dnf install nginx      # RHEL/Fedora/Rocky/Alma
    pacman -S nginx        # Arch
    emerge www-servers/nginx   # Gentoo
    slackpkg install nginx # Slackware"
    fi

    if [ -z "${MISSING}" ]; then
        return 0
    fi

    echo "" >&2
    echo "Missing prerequisites:" >&2
    echo "${MISSING}" >&2
    echo "" >&2

    if [ -t 0 ]; then
        printf "Continue anyway, or cancel and fix these first? [c/anything else cancels]: " >&2
        read -r CHOICE
        case "${CHOICE}" in
            c|C) log "Continuing despite missing prerequisites, some things may not work." ;;
            *) log "Cancelled. Fix the above, then re-run."; stop 1 ;;
        esac
    else
        log "No interactive terminal available, cancelling rather than"
        log "guessing whether you'd want to continue. Fix the above, then re-run."
        stop 1
    fi
}

setup_group() {
    if getent group "${GROUP_NAME}" >/dev/null 2>&1; then
        log "Group '${GROUP_NAME}' already exists, skipping"
    else
        log "Creating group '${GROUP_NAME}'"
        groupadd "${GROUP_NAME}"
    fi
    # Deliberately nothing here about any specific user. Adding someone
    # is a single usermod line, forever, covered in the reminder at the
    # end of this run, not something this installer does or needs to be
    # re-run for.
}

install_pam_service() {
    log "Installing PAM service file to /etc/pam.d/${GROUP_NAME}"
    cp "${SCRIPT_DIR}/pam.d/dwarvendash" "/etc/pam.d/${GROUP_NAME}"
}

setup_service_account() {
    # Dedicated, single-purpose account for the DwarvenDash process
    # itself, deliberately NOT "nobody" or any other generic shared
    # account. Group membership grants read/write into each real user's
    # own ~/.config/dwarvendash/, and widening a generic account's group
    # membership would widen every OTHER service that happens to also
    # run as that account, not just this one. Same mistake as adding
    # www-data to the shadow group, avoided the same way: give the
    # privilege to a small, dedicated identity, not a shared one.
    if id "${SERVICE_ACCOUNT}" >/dev/null 2>&1; then
        log "Service account '${SERVICE_ACCOUNT}' already exists, skipping"
    else
        log "Creating dedicated service account '${SERVICE_ACCOUNT}'"
        useradd --system --no-create-home --shell /usr/sbin/nologin "${SERVICE_ACCOUNT}"
    fi

    case " $(id -nG "${SERVICE_ACCOUNT}" 2>/dev/null) " in
        *" ${GROUP_NAME} "*)
            log "${SERVICE_ACCOUNT} already in ${GROUP_NAME}, skipping"
            ;;
        *)
            log "Adding ${SERVICE_ACCOUNT} to ${GROUP_NAME}"
            usermod -aG "${GROUP_NAME}" "${SERVICE_ACCOUNT}"
            ;;
    esac
}

install_services_systemd() {
    log "Installing systemd units"
    cp "${SCRIPT_DIR}/systemd/dwarvendash.service" /etc/systemd/system/
    cp "${SCRIPT_DIR}/systemd/dwarvendash-authcheck.service" /etc/systemd/system/
    systemctl daemon-reload
    systemctl enable dwarvendash
    systemctl enable dwarvendash-authcheck
    # restart, not "enable --now": --now only starts a unit that isn't
    # already active, it's a no-op on one that is, meaning a re-run of
    # this installer over an existing install would leave the OLD code
    # running under a freshly-copied /opt/dwarvendash it never actually
    # loaded. restart works correctly either way, whether the unit was
    # stopped or already running.
    systemctl restart dwarvendash-authcheck
    systemctl restart dwarvendash
}

install_services_sysvinit() {
    log "No systemd detected, installing plain rc scripts instead"
    mkdir -p /etc/rc.d

    cat > /etc/rc.d/rc.dwarvendash << 'EOF'
#!/bin/sh
# DwarvenDash dashboard, generated by install.sh
PIDFILE="/var/run/dwarvendash.pid"
start() {
    if [ -f "$PIDFILE" ] && kill -0 "$(cat "$PIDFILE")" 2>/dev/null; then
        echo "dwarvendash already running"; return 0
    fi
    DWARVENDASH_HOST=127.0.0.1 setsid su -s /bin/sh -c \
        "exec /usr/bin/python3 /opt/dwarvendash/server.py" __SERVICE_ACCOUNT__ \
        >> /var/log/dwarvendash.log 2>&1 < /dev/null &
    echo $! > "$PIDFILE"
    echo "Started dwarvendash"
}
stop() {
    [ -f "$PIDFILE" ] && kill "$(cat "$PIDFILE")" 2>/dev/null && rm -f "$PIDFILE"
    echo "Stopped dwarvendash"
}
case "$1" in
    start) start ;;
    stop) stop ;;
    restart) stop; sleep 1; start ;;
    *) echo "Usage: $0 {start|stop|restart}"; exit 1 ;;
esac
EOF
    sed -i "s/__SERVICE_ACCOUNT__/${SERVICE_ACCOUNT}/" /etc/rc.d/rc.dwarvendash
    chmod +x /etc/rc.d/rc.dwarvendash

    cat > /etc/rc.d/rc.dwarvendash-authcheck << 'EOF'
#!/bin/sh
# DwarvenDash auth check helper, generated by install.sh
# Runs as root deliberately, see the comment at the top of authcheck.py.
PIDFILE="/var/run/dwarvendash-authcheck.pid"
start() {
    if [ -f "$PIDFILE" ] && kill -0 "$(cat "$PIDFILE")" 2>/dev/null; then
        echo "dwarvendash-authcheck already running"; return 0
    fi
    setsid /usr/bin/python3 /opt/dwarvendash/authcheck.py \
        >> /var/log/dwarvendash-authcheck.log 2>&1 < /dev/null &
    echo $! > "$PIDFILE"
    echo "Started dwarvendash-authcheck"
}
stop() {
    [ -f "$PIDFILE" ] && kill "$(cat "$PIDFILE")" 2>/dev/null && rm -f "$PIDFILE"
    echo "Stopped dwarvendash-authcheck"
}
case "$1" in
    start) start ;;
    stop) stop ;;
    restart) stop; sleep 1; start ;;
    *) echo "Usage: $0 {start|stop|restart}"; exit 1 ;;
esac
EOF
    chmod +x /etc/rc.d/rc.dwarvendash-authcheck

    # restart, not start: the script's own start() intentionally no-ops
    # if a PID file already points at a live process, exactly right for
    # being called from boot (rc.local) where nothing should be running
    # yet, exactly wrong for being called from THIS installer, which
    # just copied fresh code into /opt/dwarvendash and needs the running
    # process to actually pick it up. Same reasoning as the systemd path
    # above: restart is correct whether this is a fresh install (nothing
    # running, restart's stop half is just a silent no-op) or a re-run
    # over an existing one (old process actually gets replaced).
    /etc/rc.d/rc.dwarvendash-authcheck restart
    /etc/rc.d/rc.dwarvendash restart

    enable_rc_local_boot_start
}

enable_rc_local_boot_start() {
    RC_LOCAL="/etc/rc.d/rc.local"
    LINE1="/etc/rc.d/rc.dwarvendash-authcheck start"
    LINE2="/etc/rc.d/rc.dwarvendash start"

    if [ ! -f "${RC_LOCAL}" ]; then
        log "Creating ${RC_LOCAL}"
        printf '#!/bin/sh\n' > "${RC_LOCAL}"
        chmod +x "${RC_LOCAL}"
    fi

    if grep -qF "${LINE2}" "${RC_LOCAL}" 2>/dev/null; then
        log "${RC_LOCAL} already starts DwarvenDash on boot, skipping"
        return 0
    fi

    log "Adding DwarvenDash startup to ${RC_LOCAL}"
    if grep -qE '^[[:space:]]*exit[[:space:]]+0[[:space:]]*$' "${RC_LOCAL}"; then
        # A trailing "exit 0" is a common convention, anything appended
        # after it would never actually run, insert before it instead.
        TMP_RC=$(mktemp)
        awk -v l1="${LINE1}" -v l2="${LINE2}" '
            /^[[:space:]]*exit[[:space:]]+0[[:space:]]*$/ && !done {
                print l1
                print l2
                done = 1
            }
            { print }
        ' "${RC_LOCAL}" > "${TMP_RC}"
        mv "${TMP_RC}" "${RC_LOCAL}"
    else
        {
            echo "${LINE1}"
            echo "${LINE2}"
        } >> "${RC_LOCAL}"
    fi
    chmod +x "${RC_LOCAL}"
}

is_stock_file() {
    # $1 = file to check, $2 = reference file to compare against.
    # -B ignores blank-line-only differences, -w ignores whitespace-only
    # differences, neither of which indicate real customization. Any
    # other difference means someone's actually edited this file, and
    # it should never be silently overwritten.
    diff -q -Bw "$1" "$2" >/dev/null 2>&1
}

# One job: decide where the site config goes. Debian and Ubuntu keep sites in sites-available/. Slackware, Arch,
# the nginx.org packages and most others have no such directory and load conf.d/*.conf instead (or, on
# Slackware, nothing at all until nginx.conf is told to). Sets NGINX_LAYOUT and NGINX_TARGET.
choose_nginx_layout() {
    if [ -d "${NGINX_DIR}/sites-available" ]; then
        NGINX_LAYOUT="sites"
        NGINX_TARGET="${NGINX_DIR}/sites-available/default"
    else
        NGINX_LAYOUT="conf.d"
        NGINX_TARGET="${NGINX_DIR}/conf.d/dwarvendash.conf"
    fi
}

interrogate_existing_setup() {
    STOCK_REF="${SCRIPT_DIR}/nginx/stock-default-reference.conf"
    INDEX_FILE="/var/www/html/index.nginx-debian.html"
    INDEX_REF="${SCRIPT_DIR}/nginx/stock-index-reference.html"

    if [ -f "${INDEX_FILE}" ]; then
        if [ ! -s "${INDEX_FILE}" ]; then
            log "Index page at ${INDEX_FILE} is empty, treating as stock"
        elif is_stock_file "${INDEX_FILE}" "${INDEX_REF}"; then
            log "Index page at ${INDEX_FILE} is the untouched stock placeholder"
        else
            log "Index page at ${INDEX_FILE} has been modified from stock,"
            log "left alone either way, this installer never touches it"
        fi
    fi

    if [ ! -f "${NGINX_TARGET}" ] || [ ! -s "${NGINX_TARGET}" ]; then
        # Missing or empty are the same case: nothing real to lose,
        # genuinely safer to overwrite than a stock file even, since
        # there's no content in it at all.
        echo "missing"
        return 0
    fi

    if is_stock_file "${NGINX_TARGET}" "${STOCK_REF}"; then
        echo "stock"
    elif grep -q "DwarvenDash nginx site config" "${NGINX_TARGET}" 2>/dev/null; then
        # Written by an earlier run of this installer. Only "current" when it is
        # exactly what this run would write; anything else (an older layout, or
        # edits made since) is the person's call, so it is asked about.
        CANDIDATE=$(mktemp)
        render_template "${TEMPLATE}" "${CANDIDATE}"
        if cmp -s "${CANDIDATE}" "${NGINX_TARGET}"; then
            echo "current"
        else
            echo "ours-changed"
        fi
        rm -f "${CANDIDATE}"
    else
        echo "customized"
    fi
}

get_ssl_cert_path() {
    # Matches only real, active "ssl_certificate <path>;" lines, never
    # "ssl_certificate_key" (no space right after the directive name
    # there) and never commented-out lines (a leading # breaks the
    # match before "ssl_certificate" is even reached).
    grep -E '^[[:space:]]*ssl_certificate[[:space:]]+' "$1" 2>/dev/null \
        | head -1 \
        | sed -E 's/^[[:space:]]*ssl_certificate[[:space:]]+//; s/;.*$//' \
        | tr -d ' \t'
}

get_ssl_key_path() {
    grep -E '^[[:space:]]*ssl_certificate_key[[:space:]]+' "$1" 2>/dev/null \
        | head -1 \
        | sed -E 's/^[[:space:]]*ssl_certificate_key[[:space:]]+//; s/;.*$//' \
        | tr -d ' \t'
}

render_template() {
    # $1 = template file, $2 = output file. Only substitutes the cert
    # placeholders if the template actually has them (the http template
    # doesn't), so this is safe to call for either template.
    TEMPLATE_FILE="$1"
    OUTPUT_FILE="$2"

    if grep -q '__CERT_FULLCHAIN_PATH__' "${TEMPLATE_FILE}"; then
        sed -e "s/__DOMAIN__/${EFFECTIVE_DOMAIN}/g" \
            -e "s#__CERT_FULLCHAIN_PATH__#${SSL_CERT_PATH}#g" \
            -e "s#__CERT_KEY_PATH__#${SSL_KEY_PATH}#g" \
            "${TEMPLATE_FILE}" > "${OUTPUT_FILE}"
    else
        sed "s/__DOMAIN__/${EFFECTIVE_DOMAIN}/g" "${TEMPLATE_FILE}" > "${OUTPUT_FILE}"
    fi

    if [ "${EFFECTIVE_DOMAIN}" = "_" ]; then
        # "_" alone isn't a real catch-all without also marking the
        # listen directives default_server, otherwise it's just an
        # oddly-named virtual host nothing would actually match.
        sed -i -e 's/listen 80;/listen 80 default_server;/' \
               -e 's/listen \[::\]:80;/listen [::]:80 default_server;/' \
               "${OUTPUT_FILE}"
    fi
}

# One job: make sure nginx.conf loads conf.d/*.conf, since the site config now lives there. It is the person's
# main config, so it is only edited when they say yes (or gave --edit-nginx-conf), a backup is taken first, and
# validate_and_reload_nginx puts the backup back if nginx then rejects the file.
ensure_conf_d_included() {
    NGINX_CONF="${NGINX_DIR}/nginx.conf"
    NGINX_CONF_BACKUP=""
    INCLUDE_LINE="${NGINX_DIR}/conf.d/*.conf"
    INCLUDE_TOOL="${SCRIPT_DIR}/tools/nginx-include.py"

    if [ ! -f "${NGINX_CONF}" ]; then
        log "No ${NGINX_CONF} found, so cannot check that it loads conf.d/*.conf."
        return 0
    fi
    INCLUDE_STATE=$(python3 "${INCLUDE_TOOL}" check "${NGINX_CONF}") || INCLUDE_STATE="unreadable"

    case "${INCLUDE_STATE}" in
        present)
            log "${NGINX_CONF} already loads conf.d/*.conf"
            note_stock_server_block
            return 0
            ;;
        missing) ;;
        *)
            log "Could not find where ${NGINX_CONF} loads site configs (${INCLUDE_STATE})."
            log "Add this line inside its http { } block yourself, then reload nginx:"
            log "  include ${INCLUDE_LINE};"
            return 0
            ;;
    esac

    log "${NGINX_CONF} does not load conf.d/*.conf, so nothing written there is used."
    if [ "${EDIT_NGINX_CONF}" != "1" ]; then
        if [ ! -t 0 ]; then
            log "No interactive terminal available, not editing your nginx.conf. Add this"
            log "line inside its http { } block (or re-run with --edit-nginx-conf), then reload nginx:"
            log "  include ${INCLUDE_LINE};"
            return 0
        fi
        printf "Add 'include %s;' to the end of its http block (backed up first)? [Y/n]: " "${INCLUDE_LINE}"
        read -r ANSWER
        case "${ANSWER}" in
            n|N) log "Not edited. Add that line to the http block yourself, then reload nginx."; return 0 ;;
        esac
    fi

    NGINX_CONF_BACKUP="${NGINX_CONF}.bak.$(date +%s)"
    log "Backing up ${NGINX_CONF} to ${NGINX_CONF_BACKUP}"
    cp -p "${NGINX_CONF}" "${NGINX_CONF_BACKUP}"
    python3 "${INCLUDE_TOOL}" add "${NGINX_CONF}" "${INCLUDE_LINE}" >/dev/null
    log "Added 'include ${INCLUDE_LINE};' to ${NGINX_CONF}"
    note_stock_server_block
}

# One job: say so when nginx.conf has a server block of its own, because it answers alongside ours (Slackware
# ships one for localhost).
note_stock_server_block() {
    if grep -Eq '^[[:space:]]*server[[:space:]]*\{' "${NGINX_CONF}" 2>/dev/null; then
        log "Note: ${NGINX_CONF} has a server block of its own (the stock one). It still"
        log "answers requests that do not match DwarvenDash's; remove it if you want only DwarvenDash."
    fi
}

# One job: reload a running nginx, whichever way this system does it. Returns 1 when none of them worked.
reload_nginx() {
    systemctl reload nginx 2>/dev/null && return 0
    service nginx reload 2>/dev/null && return 0
    [ -x /etc/rc.d/rc.nginx ] && /etc/rc.d/rc.nginx reload 2>/dev/null && return 0
    nginx -s reload 2>/dev/null
}

# One job: start nginx when it is not running, whichever way this system does it (a reload cannot: Fedora and RHEL
# leave nginx stopped after installing it). Restart rather than start, so a running one that merely refused to
# reload is covered too. Returns 1 when none of them worked.
start_nginx() {
    systemctl restart nginx 2>/dev/null && return 0
    service nginx restart 2>/dev/null && return 0
    [ -x /etc/rc.d/rc.nginx ] && /etc/rc.d/rc.nginx restart 2>/dev/null && return 0
    return 1
}

# One job: check the nginx config as written and reload nginx. A bad config is reported and never reloaded,
# and an nginx.conf this run edited goes back to what it was. With the argument "start" (install, not uninstall),
# an nginx that will not reload is started, since the dashboard is only reachable through it.
validate_and_reload_nginx() {
    if ! command -v nginx >/dev/null 2>&1; then
        log "nginx not found on PATH, skipping validation and reload, do it manually."
        return 0
    fi
    log "Validating nginx config"
    if nginx -t 2>&1; then
        log "Reloading nginx"
        if ! reload_nginx; then
            if [ "${1:-}" = "start" ]; then
                log "nginx would not reload, most likely because it is not running (Fedora and RHEL do not start"
                log "it after installing it). Starting it"
                if start_nginx; then
                    log "nginx is running now"
                    if command -v systemctl >/dev/null 2>&1 && ! systemctl is-enabled --quiet nginx 2>/dev/null; then
                        log "It was not set to start at boot, so after a reboot the dashboard is gone until you run:"
                        log "  sudo systemctl enable nginx"
                    fi
                    return 0
                fi
            fi
            log "Could not reload or start nginx. Start it yourself:"
            log "  sudo systemctl restart nginx       # systemd"
            log "  sudo /etc/rc.d/rc.nginx restart    # Slackware"
        fi
        return 0
    fi
    if [ -n "${NGINX_CONF_BACKUP:-}" ]; then
        cp -p "${NGINX_CONF_BACKUP}" "${NGINX_CONF}"
        log "nginx rejected the config after ${NGINX_CONF} was edited, so it has been put back"
        log "exactly as it was (backup kept at ${NGINX_CONF_BACKUP})."
    fi
    log "nginx config validation FAILED, not reloading, the broken"
    log "config is still written to disk, fix it and run:"
    log "  sudo nginx -t && sudo systemctl reload nginx"
    log "(this does not affect group membership or the account setup"
    log "above, those already succeeded regardless of this)"
}

# One job: say whether SELinux is enforcing on this machine. No getenforce means no SELinux (Debian, Slackware, Arch).
selinux_enforcing() {
    command -v getenforce >/dev/null 2>&1 && [ "$(getenforce 2>/dev/null)" = "Enforcing" ]
}

# One job: say whether SELinux already lets nginx connect to the local ports DwarvenDash listens on.
selinux_proxy_allowed() {
    getsebool "${SELINUX_BOOL}" 2>/dev/null | grep -q -- '--> on'
}

# One job: on an enforcing SELinux system (Fedora, RHEL, Rocky, Alma), let nginx connect to DwarvenDash's local
# ports. SELinux refuses that by default, and nginx then answers every request with a 500 because the sign-in
# check it makes first (to 127.0.0.1:8091) is denied. It is a system-wide policy change, so it is asked about
# (or given with --allow-selinux), and a marker is kept so uninstall turns it off again only if this run turned it on.
allow_selinux_proxy() {
    selinux_enforcing || return 0
    if selinux_proxy_allowed; then
        log "SELinux is enforcing and already lets nginx connect to local ports (${SELINUX_BOOL})"
        return 0
    fi
    COMMAND="setsebool -P ${SELINUX_BOOL} on"
    log "SELinux is enforcing, and it stops nginx connecting to DwarvenDash's local ports"
    log "(without this, every page is a 500 error). The fix is one setting: ${SELINUX_BOOL}."
    if ! command -v setsebool >/dev/null 2>&1; then
        log "setsebool was not found (policycoreutils). Install it and run: ${COMMAND}"
        return 0
    fi
    if [ "${ALLOW_SELINUX}" != "1" ]; then
        if [ ! -t 0 ]; then
            log "No interactive terminal available, not changing SELinux. Run this yourself"
            log "(or re-run with --allow-selinux): ${COMMAND}"
            return 0
        fi
        printf "Turn on %s now (system-wide, kept across reboots)? [Y/n]: " "${SELINUX_BOOL}"
        read -r ANSWER
        case "${ANSWER}" in
            n|N) log "Not changed. Until you run: ${COMMAND}"; log "nginx cannot reach DwarvenDash."; return 0 ;;
        esac
    fi
    if ${COMMAND}; then
        mkdir -p "${STATE_DIR}"
        : > "${STATE_DIR}/selinux-proxy-enabled"
        log "SELinux now lets nginx connect to local ports (${SELINUX_BOOL} on)"
    else
        log "Could not set it. Run this yourself: ${COMMAND}"
    fi
}

# One job: before DwarvenDash's site config replaces the one that was in place, keep a copy of that original,
# once, so uninstall can put back exactly what the system had. Nothing is kept when there was nothing there, when
# it is already DwarvenDash's own, or when a copy is already held (a re-run must not replace the real original
# with DwarvenDash's own file).
save_original_default() {
    [ -s "${NGINX_TARGET}" ] || return 0
    grep -q "DwarvenDash nginx site config" "${NGINX_TARGET}" 2>/dev/null && return 0
    [ -f "${STATE_DIR}/original-default" ] && return 0
    mkdir -p "${STATE_DIR}"
    cp -p "${NGINX_TARGET}" "${STATE_DIR}/original-default"
    log "Keeping a copy of the original ${NGINX_TARGET}, so uninstall can put it back"
}

install_nginx_config() {
    if [ -z "${DOMAIN:-}" ]; then
        log "No domain given (see --domain). DwarvenDash doesn't need one,"
        log "it's just a webpage, using a catch-all config reachable by IP"
        log "or hostname directly. Pass --domain later for a real vhost"
        log "and/or SSL."
        EFFECTIVE_DOMAIN="_"
    else
        EFFECTIVE_DOMAIN="${DOMAIN}"
    fi

    choose_nginx_layout
    log "nginx layout: ${NGINX_LAYOUT} (site config: ${NGINX_TARGET})"

    # Wildcard certs are real and valid (yes, including via Certbot with
    # DNS-01 validation), and a single-site config can legitimately
    # present one even on a catch-all "_" server_name, there's no
    # competing cert nginx would need to choose between via SNI. So
    # detection always runs, never gated on whether a specific --domain
    # was given, an existing real cert is worth reusing either way.
    SSL_CERT_PATH=""
    SSL_KEY_PATH=""
    if [ -f "${NGINX_TARGET}" ]; then
        SSL_CERT_PATH=$(get_ssl_cert_path "${NGINX_TARGET}")
        SSL_KEY_PATH=$(get_ssl_key_path "${NGINX_TARGET}")
    fi

    if [ -n "${SSL_CERT_PATH}" ] && [ -n "${SSL_KEY_PATH}" ] \
        && [ -f "${SSL_CERT_PATH}" ] && [ -f "${SSL_KEY_PATH}" ]; then
        log "Found real SSL cert configuration already in place, reusing it as-is:"
        log "  cert: ${SSL_CERT_PATH}"
        log "  key:  ${SSL_KEY_PATH}"
        TEMPLATE="${SCRIPT_DIR}/nginx/dwarvendash-https.conf"
    else
        log "No SSL certificate configuration found in the existing nginx"
        log "config (checked what nginx itself already references, not any"
        log "particular tool's directory convention). Using plain HTTP."
        log "Add SSL later with whatever tool you like, then re-run this"
        log "installer, it'll detect and reuse it automatically."
        TEMPLATE="${SCRIPT_DIR}/nginx/dwarvendash-http.conf"
    fi

    # The sign-in wall is one shared file, included by the site config and by
    # every app that has a port of its own. Always current, never customised.
    mkdir -p "${NGINX_DIR}/dwarvendash-apps" "${NGINX_DIR}/dwarvendash-ports" "$(dirname "${NGINX_TARGET}")"
    cp "${SCRIPT_DIR}/nginx/dwarvendash-gate.conf" "${NGINX_DIR}/dwarvendash-gate.conf"

    STATE=$(interrogate_existing_setup)
    ACTION="overwrite"

    case "${STATE}" in
        missing)
            log "No existing nginx site config, installing fresh"
            ;;
        stock)
            log "Existing nginx config is the untouched stock Debian/Ubuntu default, safe to replace"
            ;;
        current)
            log "Existing nginx config is already exactly what this install writes, rewriting it as is"
            ;;
        customized|ours-changed)
            log "Existing nginx config is not stock and not what this install writes, NOT auto-replacing it"
            if [ -t 0 ]; then
                echo ""
                if [ "${STATE}" = "ours-changed" ]; then
                    echo "Your ${NGINX_TARGET} is a DwarvenDash config that"
                    echo "differs from what this version would write: an older DwarvenDash"
                    echo "layout, or edits made since."
                elif [ "${NGINX_LAYOUT}" = "sites" ]; then
                    echo "Your ${NGINX_TARGET} doesn't match the stock"
                    echo "Debian/Ubuntu default, it's been customized somehow."
                else
                    echo "${NGINX_TARGET} exists and is not a DwarvenDash config."
                fi
                echo ""
                echo "  [o] Overwrite it anyway (backed up first either way)"
                if [ "${NGINX_LAYOUT}" = "sites" ]; then
                    echo "  [s] Install DwarvenDash as a separate file alongside it instead"
                fi
                echo "  [c] Cancel nginx setup, do it yourself later"
                printf "Choice [o/s/c]: "
                read -r CHOICE
            else
                log "No interactive terminal available, defaulting to the safe option:"
                if [ "${NGINX_LAYOUT}" = "sites" ]; then
                    log "installing alongside rather than guessing whether to overwrite."
                    CHOICE="s"
                else
                    log "leaving it alone rather than guessing whether to overwrite."
                    CHOICE="c"
                fi
            fi

            case "${CHOICE}" in
                o|O) ACTION="overwrite" ;;
                s|S) if [ "${NGINX_LAYOUT}" = "sites" ]; then ACTION="alongside"; else ACTION="cancel"; fi ;;
                *) ACTION="cancel" ;;
            esac
            if [ "${ACTION}" = "cancel" ]; then
                log "Cancelled, nginx config not touched."
                return 0
            fi
            ;;
    esac

    if [ "${ACTION}" = "alongside" ]; then
        ALONGSIDE_TARGET="${NGINX_DIR}/sites-available/dwarvendash"
        log "Installing as a separate file: ${ALONGSIDE_TARGET}"
        render_template "${TEMPLATE}" "${ALONGSIDE_TARGET}"
        echo ""
        echo "This was NOT symlinked into sites-enabled/ or merged into your"
        echo "existing config, since that existing config is customized and"
        echo "auto-merging isn't safe to guess at. To actually enable it:"
        echo ""
        echo "  1. Check ${ALONGSIDE_TARGET} doesn't collide with your existing"
        echo "     config (same server_name+port combination as something else)"
        echo "  2. sudo ln -s ${ALONGSIDE_TARGET} ${NGINX_DIR}/sites-enabled/dwarvendash"
        echo "  3. sudo nginx -t && sudo systemctl reload nginx"
        echo ""
        return 0
    fi

    if [ -f "${NGINX_TARGET}" ]; then
        BACKUP="${NGINX_TARGET}.bak.$(date +%s)"
        log "Backing up existing config to ${BACKUP}"
        cp "${NGINX_TARGET}" "${BACKUP}"
    fi

    save_original_default
    log "Installing nginx config for: ${EFFECTIVE_DOMAIN}"
    render_template "${TEMPLATE}" "${NGINX_TARGET}"

    if [ "${NGINX_LAYOUT}" = "conf.d" ]; then
        ensure_conf_d_included
    fi
    validate_and_reload_nginx start
}

# One job: the reminder that nobody can log in yet. It is the very last thing the installer prints, so it cannot
# scroll away under the rest, and always the same text: adding someone is this one line, forever, whether it is
# the first person or the fiftieth, and this installer never needs to run again for it.
print_group_reminder() {
    echo "" >&2
    echo "================================================================" >&2
    echo "  Nobody can log in until they're in the '${GROUP_NAME}' group." >&2
    echo "  As root, whenever, for anyone:" >&2
    echo "    sudo usermod -aG ${GROUP_NAME} <username>" >&2
    echo "" >&2
    echo "  Takes effect immediately, no logout/login needed, the auth" >&2
    echo "  check reads group membership fresh on every request. Their" >&2
    echo "  config gets set up automatically the first time they log in." >&2
    echo "" >&2
    echo "  '${SERVICE_ACCOUNT}' is separate, an internal system account," >&2
    echo "  already in the group automatically, needs no attention from you." >&2
    if [ -d /etc/fail2ban ]; then
        echo "" >&2
        echo "  fail2ban is installed. To ban repeated failed logins, see" >&2
        echo "  'fail2ban' in docs/INSTALL.md (a filter and jail are in fail2ban/)." >&2
    fi
    echo "================================================================" >&2
}

print_summary() {
    log "Done."
    log "App: ${INSTALL_DIR}"
    log "Per-user config is provisioned automatically on first login now,"
    log "not at install time, nothing to do for any user you add later."

    echo "" >&2
    echo "  This installer only sets up the dashboard itself. To add an" >&2
    echo "  app (qBittorrent, Jackett, anything else with a real service" >&2
    echo "  file), same script, different command:" >&2
    echo "" >&2
    echo "    sudo ${SCRIPT_DIR}/install.sh register --app <name>" >&2
    echo "" >&2
    echo "  Once, ever, per app. After that every group member adds their" >&2
    echo "  own instance straight from their dashboard, no admin action" >&2
    echo "  needed per person. To remove an app from the catalog entirely" >&2
    echo "  later (stops it for everyone who has an instance, not just a" >&2
    echo "  catalog edit):" >&2
    echo "" >&2
    echo "    sudo ${SCRIPT_DIR}/install.sh unregister --app <name>" >&2
    echo "" >&2
    echo "  Full command list: sudo ${SCRIPT_DIR}/install.sh --help" >&2
    echo "  Full walkthrough, including what to do when the port can't" >&2
    echo "  be auto-derived: docs/APPS.md, 'Adding apps'." >&2
    echo "================================================================" >&2

    print_group_reminder
}

# ---------------------------------------------------------------------
# Uninstall. One function per job, run in this order by run_uninstall:
# the group is emptied first so that cleanup (which treats anyone not in the group as gone) removes every
# instance, ACL and launcher button itself, with the same teardown the dashboard's remove button uses, and only
# then is what the installer put down taken away.
# ---------------------------------------------------------------------

UNINSTALL_PLAN="Uninstalling DwarvenDash will:
  1. take every account out of the '${GROUP_NAME}' group
  2. run cleanup, which stops every user's app instances and removes their routing, ACLs and launcher buttons
  3. stop and remove both DwarvenDash services (and their rc.local lines on sysvinit)
  4. turn ${SELINUX_BOOL} off again, only if the installer turned it on (SELinux systems)
  5. put the default nginx site back as it was before DwarvenDash (or a plain one with its welcome page, if that
     copy is gone) and remove DwarvenDash's nginx files
  6. remove ${INSTALL_DIR}, /etc/dwarvendash, /etc/pam.d/${GROUP_NAME} and the log files
  7. delete the '${SERVICE_ACCOUNT}' account and the '${GROUP_NAME}' group
Never touched: home directories, each person's ~/.config/dwarvendash, bookmarks, fail2ban files you copied in,
and any edit this installer made to nginx.conf."

# One job: the "are you sure". Returns 1 when the answer is no, or when there is no terminal to ask on.
uninstall_confirm() {
    echo "${UNINSTALL_PLAN}"
    echo ""
    if [ "${UNINSTALL_YES}" -eq 1 ]; then
        return 0
    fi
    if [ ! -t 0 ]; then
        echo "No terminal to ask on. Nothing was changed. Run again with --yes to go ahead." >&2
        return 1
    fi
    printf "Type 'uninstall' to go ahead: "
    read -r ANSWER
    [ "${ANSWER}" = "uninstall" ]
}

# One job: take every account out of the group. A person whose primary group it is cannot be taken out this way
# and is reported.
uninstall_empty_group() {
    getent group "${GROUP_NAME}" >/dev/null 2>&1 || return 0
    log "Taking every account out of '${GROUP_NAME}'"
    MEMBERS=$(getent group "${GROUP_NAME}" | cut -d: -f4 | tr ',' ' ')
    for MEMBER in ${MEMBERS}; do
        gpasswd -d "${MEMBER}" "${GROUP_NAME}" >/dev/null 2>&1 || log "Could not take ${MEMBER} out of ${GROUP_NAME}"
    done
}

# One job: the cleanup pass, the same one `cleanup --yes` runs.
uninstall_cleanup() {
    log "Running cleanup"
    python3 "${SCRIPT_DIR}/tools/dwarven-provision.py" --cleanup --yes
}

# One job: stop both services and remove their files, on whichever init system this is.
uninstall_services() {
    log "Stopping and removing the DwarvenDash services"
    if [ "$(detect_init)" = "systemd" ]; then
        for UNIT in dwarvendash dwarvendash-authcheck; do
            systemctl disable --now "${UNIT}" >/dev/null 2>&1 || true
            rm -f "${ROOT_DIR}/etc/systemd/system/${UNIT}.service"
        done
        systemctl daemon-reload || true
    else
        for RC in rc.dwarvendash rc.dwarvendash-authcheck; do
            [ -x "${ROOT_DIR}/etc/rc.d/${RC}" ] && "${ROOT_DIR}/etc/rc.d/${RC}" stop >/dev/null 2>&1 || true
            rm -f "${ROOT_DIR}/etc/rc.d/${RC}"
        done
        if [ -f "${ROOT_DIR}/etc/rc.d/rc.local" ]; then
            sed -i '\#/etc/rc.d/rc.dwarvendash#d' "${ROOT_DIR}/etc/rc.d/rc.local"
        fi
        rm -f "${ROOT_DIR}/var/run/dwarvendash.pid" "${ROOT_DIR}/var/run/dwarvendash-authcheck.pid"
    fi
}

# One job: remove the files the installer copied outside nginx.
# One job: turn the SELinux setting back off, but only when the installer was the one that turned it on.
uninstall_selinux() {
    [ -f "${STATE_DIR}/selinux-proxy-enabled" ] || return 0
    if command -v setsebool >/dev/null 2>&1 && setsebool -P "${SELINUX_BOOL}" off; then
        log "SELinux setting ${SELINUX_BOOL} turned off again (the installer had turned it on)"
    else
        log "Could not turn ${SELINUX_BOOL} off. To do it yourself: setsebool -P ${SELINUX_BOOL} off"
    fi
}

uninstall_files() {
    log "Removing ${INSTALL_DIR}, /etc/dwarvendash, the PAM file and the logs"
    rm -rf "${ROOT_DIR}${INSTALL_DIR}" "${ROOT_DIR}/etc/dwarvendash"
    rm -f "${ROOT_DIR}/etc/pam.d/${GROUP_NAME}" "${ROOT_DIR}/var/log/dwarvendash.log" "${ROOT_DIR}/var/log/dwarvendash-authcheck.log"
}

# One job: write the default nginx site that serves the welcome page, over HTTPS as well when a certificate
# (path $2, key $3) was in use. $1 is the file to write.
write_default_site() {
    {
        echo "server {"
        echo "    listen 80 default_server;"
        echo "    listen [::]:80 default_server;"
        if [ -n "${2:-}" ] && [ -n "${3:-}" ]; then
            echo "    listen 443 ssl default_server;"
            echo "    listen [::]:443 ssl default_server;"
            echo "    ssl_certificate ${2};"
            echo "    ssl_certificate_key ${3};"
        fi
        echo "    root ${WWW_DIR};"
        echo "    index index.html index.htm index.nginx-debian.html;"
        echo "    server_name _;"
        echo "    location / {"
        echo "        try_files \$uri \$uri/ =404;"
        echo "    }"
        echo "}"
    } > "$1"
}

# One job: make sure the stock welcome page exists, for the default site to serve. Only when the web root has no
# index page at all, so a page you made is never replaced.
restore_welcome_page() {
    for PAGE in index.html index.htm index.nginx-debian.html; do
        [ -f "${WWW_DIR}/${PAGE}" ] && return 0
    done
    log "Restoring the stock welcome page in ${WWW_DIR}"
    mkdir -p "${WWW_DIR}"
    cp "${SCRIPT_DIR}/nginx/stock-index-reference.html" "${WWW_DIR}/index.nginx-debian.html"
}

# One job: undo the nginx side. A site config DwarvenDash wrote goes back to the default site that was there before
# (Debian and Ubuntu: the copy taken at install, else a plain one serving the welcome page, over HTTPS too if the
# DwarvenDash one was), or is removed (conf.d layouts).
# A config that is not ours is left alone, and if it still mentions DwarvenDash its nginx files are kept too, so
# nginx is never left pointing at something missing.
uninstall_nginx_config() {
    choose_nginx_layout
    KEEP_PIECES=0
    if [ -f "${NGINX_TARGET}" ] && grep -q "DwarvenDash nginx site config" "${NGINX_TARGET}" 2>/dev/null; then
        CERT=$(get_ssl_cert_path "${NGINX_TARGET}")
        KEY=$(get_ssl_key_path "${NGINX_TARGET}")
        if [ "${NGINX_LAYOUT}" = "sites" ]; then
            if [ -s "${STATE_DIR}/original-default" ]; then
                log "Putting back the nginx default site that was here before DwarvenDash"
                cp -p "${STATE_DIR}/original-default" "${NGINX_TARGET}"
            else
                log "No copy of the original default site was kept, writing a plain one${CERT:+ (over HTTPS with the same certificate)}"
                write_default_site "${NGINX_TARGET}" "${CERT}" "${KEY}"
            fi
            restore_welcome_page
        else
            log "Removing ${NGINX_TARGET}"
            rm -f "${NGINX_TARGET}"
        fi
    elif [ -f "${NGINX_TARGET}" ] && grep -q "dwarvendash" "${NGINX_TARGET}" 2>/dev/null; then
        log "${NGINX_TARGET} was edited and still mentions DwarvenDash, left alone along with its nginx files"
        KEEP_PIECES=1
    fi
    if [ "${KEEP_PIECES}" -eq 0 ]; then
        log "Removing DwarvenDash's nginx files"
        rm -rf "${NGINX_DIR}/dwarvendash-apps" "${NGINX_DIR}/dwarvendash-ports"
        rm -f "${NGINX_DIR}/dwarvendash-gate.conf" "${NGINX_DIR}"/sites-available/dwarvendash* \
            "${NGINX_DIR}"/sites-enabled/dwarvendash* "${NGINX_DIR}"/conf.d/dwarvendash*
    fi
    validate_and_reload_nginx
}

# One job: delete the service account and the group, last, once nothing refers to them.
uninstall_account() {
    log "Deleting the '${SERVICE_ACCOUNT}' account and the '${GROUP_NAME}' group"
    if id "${SERVICE_ACCOUNT}" >/dev/null 2>&1; then
        userdel "${SERVICE_ACCOUNT}" || log "Could not delete ${SERVICE_ACCOUNT}"
    fi
    if getent group "${GROUP_NAME}" >/dev/null 2>&1; then
        groupdel "${GROUP_NAME}" || log "Could not delete group ${GROUP_NAME}"
    fi
}

run_uninstall() {
    UNINSTALL_YES=0
    for ARG in "$@"; do
        case "${ARG}" in
            --yes|-y) UNINSTALL_YES=1 ;;
            *) echo "Unknown argument: ${ARG}" >&2; stop 1 ;;
        esac
    done
    uninstall_confirm || stop 2
    uninstall_empty_group
    uninstall_cleanup
    uninstall_services
    uninstall_selinux
    uninstall_nginx_config
    uninstall_files
    uninstall_account
    echo ""
    echo "DwarvenDash is uninstalled. Left in place: each person's ~/.config/dwarvendash, any nginx.conf include line"
    echo "this installer added, and fail2ban files you copied in. Remove those by hand if you want them gone."
}

usage() {
    echo "Usage: $0 <command> [options]"
    echo ""
    echo "Commands:"
    echo ""
    echo "  install [--domain <your.domain.com>]"
    echo "      Set up the dashboard itself: group, service account, PAM,"
    echo "      core services, nginx. This is also what runs if you don't"
    echo "      give a command at all, for backward compatibility."
    echo ""
    echo "  register --app <name> [--base-port-seed <n>] [--url-prefix </x/>]"
    echo "            [--exec-template '<cmd with {port}>'] [--port-flag '--port={port}']"
    echo "            [--prefix-mode strip|keep|script-name|own-port] [--public-port <n>]"
    echo "      Make an app (qBittorrent, Jackett, anything with a real"
    echo "      service file) available to everyone in the dwarvendash"
    echo "      group. Once, ever, per app. Requires a real, pre-existing"
    echo "      service file for it first, that's the actual proof it's"
    echo "      meant to run headless at all. After this, every group"
    echo "      member adds their own instance straight from their own"
    echo "      dashboard, no further admin action needed for anyone."
    echo "      Without --prefix-mode, a running copy of the app is asked how it"
    echo "      wants to be served (see probe) and that is what gets registered."
    echo ""
    echo "  probe --app <name> (--probe-port <n> | --user <name>) [--probe-path </x/>]"
    echo "      Ask a RUNNING app how it wants to be served: under /<app>/ as"
    echo "      it is, with the prefix kept, told its mount point, or on a port"
    echo "      of its own (for apps that insist on living at the site root)."
    echo "      Prints the exact register command. Changes nothing."
    echo ""
    echo "  unregister --app <name> [--yes]"
    echo "      Remove an app from the group's catalog entirely. Real"
    echo "      teardown, not cosmetic: stops and removes EVERY current"
    echo "      user's instance first, then the shared nginx routing and"
    echo "      the catalog record. Asks for confirmation unless --yes is"
    echo "      given."
    echo ""
    echo "  version"
    echo "      Print the DwarvenDash version."
    echo ""
    echo "  cleanup [--yes]"
    echo "      Remove leftovers from users and apps that have gone away:"
    echo "      accounts deleted or taken out of the dwarvendash group, apps"
    echo "      uninstalled or removed from DwarvenDash. Shows what it found"
    echo "      first and asks, --yes skips the question. Never touches home"
    echo "      directories, config files or bookmarks."
    echo ""
    echo "  uninstall [--yes]"
    echo "      Remove DwarvenDash completely: takes everyone out of the group,"
    echo "      runs cleanup, removes the services and files, puts the nginx"
    echo "      site config back to the stock page, deletes the service account"
    echo "      and group. Shows the plan first and asks (type 'uninstall');"
    echo "      with no terminal it changes nothing unless --yes is given."
    echo "      Home directories and each person's config are never touched."
    echo ""
    echo "  provision --app <name> --user <username> --uid <uid>"
    echo "      Admin provisions a specific instance directly for someone,"
    echo "      skipping their own self-service step. Registers the app"
    echo "      first if it isn't already."
    echo ""
    echo "  --install-deps      with 'install': install python-pam and six with pip"
    echo "                      if they are missing, without asking."
    echo "  --edit-nginx-conf   with 'install': when nginx.conf does not load conf.d/*.conf"
    echo "                      (no sites-available/, as on Slackware), add that line to its"
    echo "                      http block without asking. A backup is made, and put back if"
    echo "                      nginx then rejects the file."
    echo "  --allow-selinux     with 'install': on an enforcing SELinux system (Fedora, RHEL), turn on"
    echo "                      ${SELINUX_BOOL} without asking, so nginx can reach DwarvenDash."
    echo "                      Without it a terminal is asked; with no terminal nothing is changed."
    echo "                      Uninstall turns it back off only if the installer turned it on."
    echo "  --domain  your real domain, for a proper vhost and SSL detection,"
    echo "            only meaningful with 'install'. Not required, without"
    echo "            it nginx still gets configured, just with a catch-all"
    echo "            reachable by IP or hostname directly."
    echo ""
    echo "There's no separate 'add user' command, adding someone who can log"
    echo "in is a single usermod line, any time, forever, see the reminder"
    echo "'install' prints at the end. Not something re-running this does."
}

# Subcommand dispatch. register/unregister/provision all forward straight
# into tools/dwarven-provision.py, the actual logic lives there, this is
# routing only, so there's exactly one executable anyone needs to find in
# the first place, not a script for installing and a DIFFERENT, easy-to-
# miss one buried in a subfolder for everything after that.
case "${1:-}" in
    register)
        shift
        require_root
        exec python3 "${SCRIPT_DIR}/tools/dwarven-provision.py" --register-only "$@"
        ;;
    unregister)
        shift
        require_root
        exec python3 "${SCRIPT_DIR}/tools/dwarven-provision.py" --unregister "$@"
        ;;
    version|--version|-V)
        echo "DwarvenDash $(cat "${SCRIPT_DIR}/app/VERSION" 2>/dev/null || echo unknown)"
        exit 0
        ;;
    probe)
        shift
        exec python3 "${SCRIPT_DIR}/tools/dwarven-provision.py" --probe "$@"
        ;;
    cleanup|--cleanup)
        shift
        require_root
        exec python3 "${SCRIPT_DIR}/tools/dwarven-provision.py" --cleanup "$@"
        ;;
    uninstall)
        shift
        require_root
        run_uninstall "$@"
        exit 0
        ;;
    provision)
        shift
        require_root
        exec python3 "${SCRIPT_DIR}/tools/dwarven-provision.py" "$@"
        ;;
    install)
        shift
        ;;
    -h|--help|help)
        usage
        exit 0
        ;;
    "")
        # No command given: default to install, same as always, existing
        # muscle memory (`sudo sh install.sh`) keeps working unchanged.
        ;;
    --domain|--install-deps|--edit-nginx-conf|--allow-selinux)
        # Old-style invocation, --domain with no leading "install", still
        # supported rather than breaking anyone's existing script/habit.
        ;;
    *)
        echo "Unknown command: $1" >&2
        usage
        stop 1
        ;;
esac

DOMAIN=""

while [ $# -gt 0 ]; do
    case "$1" in
        --domain) DOMAIN="${2:-}"; shift 2 ;;
        --install-deps) INSTALL_DEPS=1; shift ;;
        --edit-nginx-conf) EDIT_NGINX_CONF=1; shift ;;
        --allow-selinux) ALLOW_SELINUX=1; shift ;;
        -h|--help) usage; exit 0 ;;
        *) echo "Unknown argument: $1" >&2; usage; stop 1 ;;
    esac
done

require_root

INIT_SYSTEM=$(detect_init)
log "Detected init system: ${INIT_SYSTEM}"

check_prerequisites
install_app_files
setup_group
setup_service_account
install_pam_service

if [ "${INIT_SYSTEM}" = "systemd" ]; then
    install_services_systemd
else
    install_services_sysvinit
fi

install_nginx_config
allow_selinux_proxy
print_summary
