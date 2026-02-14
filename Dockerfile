FROM certbot/dns-ovh:latest

RUN python3 -m pip install --upgrade certbot certbot-dns-ovh
RUN mkdir -p /app /var/log

COPY entrypoint.py /app/entrypoint.py

VOLUME ["/etc/letsencrypt"]

ENTRYPOINT ["python3", "/app/entrypoint.py"]
