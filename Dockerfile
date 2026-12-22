FROM ghcr.io/xtls/xray-core:26.11.9

COPY config.json /etc/xray/config.json

EXPOSE 3000

ENTRYPOINT ["xray"]
CMD ["run", "-c", "/etc/xray/config.json"]
