FROM alpine:3.23
RUN apk add --no-cache openvpn iproute2 python3
COPY run.py /usr/local/bin/openvpn-subnet-client.py
ENTRYPOINT ["python3", "-u", "/usr/local/bin/openvpn-subnet-client.py"]
