#!/usr/bin/env python3
import os
import sys
import json
import shlex
import logging
import subprocess

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
log = logging.getLogger("ovhcerts")

CREDENTIALS_PATH = "/app/ovhapi"
DNS_CONFIG_PATH = "/app/dns/dns.json"
CERTBOT_BIN = "/usr/local/bin/certbot"
LOG_PATH = "/var/log/certbot.log"
CRON_SCRIPTS_DIR = "/app/cron-scripts"


def write_credentials():
    env_keys = [
        ("dns_ovh_endpoint", "DNS_OVH_ENDPOINT"),
        ("dns_ovh_application_key", "DNS_OVH_APPLICATION_KEY"),
        ("dns_ovh_application_secret", "DNS_OVH_APPLICATION_SECRET"),
        ("dns_ovh_consumer_key", "DNS_OVH_CONSUMER_KEY"),
    ]

    lines = []
    for ini_key, env_key in env_keys:
        value = os.environ.get(env_key)
        if not value:
            log.error("Variable d'environnement manquante : %s", env_key)
            sys.exit(1)
        lines.append(f"{ini_key} = {value}")

    with open(CREDENTIALS_PATH, "w") as f:
        f.write("\n".join(lines) + "\n")

    os.chmod(CREDENTIALS_PATH, 0o600)
    log.info("Credentials ecrits dans %s", CREDENTIALS_PATH)


def load_dns_config():
    if not os.path.exists(DNS_CONFIG_PATH):
        log.warning("%s introuvable, aucun certificat a gerer", DNS_CONFIG_PATH)
        return []

    with open(DNS_CONFIG_PATH) as f:
        entries = json.load(f)

    for i, entry in enumerate(entries):
        for field in ("email", "cert_name", "domains", "cron"):
            if field not in entry:
                log.error("Entree %d : champ '%s' manquant", i, field)
                sys.exit(1)

    log.info("%d entree(s) chargee(s) depuis %s", len(entries), DNS_CONFIG_PATH)
    return entries


def build_certbot_cmd(entry):
    cmd = [
        CERTBOT_BIN, "certonly",
        "--dns-ovh",
        "--dns-ovh-credentials", CREDENTIALS_PATH,
        "--dns-ovh-propagation-seconds", "60",
        "--non-interactive",
        "--agree-tos",
        "--email", entry["email"],
        "--cert-name", entry["cert_name"],
    ]
    for domain in entry["domains"]:
        cmd.extend(["-d", domain])
    return cmd


def run_certbot(entry):
    cmd = build_certbot_cmd(entry)
    log.info("Execution : %s", " ".join(cmd))
    result = subprocess.run(cmd)
    if result.returncode != 0:
        log.warning("certbot a echoue pour %s (code %d)", entry["cert_name"], result.returncode)
    else:
        log.info("Certificat %s traite", entry["cert_name"])
    return result.returncode


def setup_cron(entries):
    os.makedirs(CRON_SCRIPTS_DIR, exist_ok=True)
    cron_lines = []

    for i, entry in enumerate(entries):
        script_path = os.path.join(CRON_SCRIPTS_DIR, f"cert_{i}.sh")
        cmd = build_certbot_cmd(entry)
        cmd_str = " ".join(shlex.quote(c) for c in cmd)

        with open(script_path, "w") as f:
            f.write("#!/bin/sh\n")
            f.write(f'echo "[$(date)] Renouvellement {entry["cert_name"]}..." >> {LOG_PATH}\n')
            f.write(f"{cmd_str} >> {LOG_PATH} 2>&1\n")

        os.chmod(script_path, 0o755)
        cron_lines.append(f'{entry["cron"]} {script_path}')

    crontab = "\n".join(cron_lines) + "\n"

    proc = subprocess.run(
        ["crontab", "-"],
        input=crontab,
        text=True,
    )
    if proc.returncode != 0:
        log.error("Impossible d'installer le crontab")
        sys.exit(1)

    log.info("Crontab installe avec %d entree(s) :", len(cron_lines))
    for line in cron_lines:
        log.info("  %s", line)


def main():
    log.info("=== OVH Certbot Manager ===")

    write_credentials()
    entries = load_dns_config()

    if not entries:
        log.warning("Aucune entree, rien a faire.")
        sys.exit(0)

    run_on_start = os.environ.get("RUN_ON_START", "true").lower() == "true"
    if run_on_start:
        log.info("--- Execution initiale ---")
        for entry in entries:
            run_certbot(entry)

    log.info("--- Configuration cron ---")
    setup_cron(entries)

    log.info("--- Demarrage crond ---")
    os.makedirs("/var/log", exist_ok=True)
    open(LOG_PATH, "a").close()

    # Tail the log in background so docker logs shows certbot output
    subprocess.Popen(["tail", "-F", LOG_PATH])

    # Start crond in foreground
    os.execvp("crond", ["crond", "-f", "-l", "2"])


if __name__ == "__main__":
    main()
