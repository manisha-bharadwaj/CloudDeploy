FROM alpine:3.20

WORKDIR /app
COPY handler.sh /app/handler.sh
RUN sed -i 's/\r$//' /app/handler.sh && chmod +x /app/handler.sh

ENV PORT=8080
ENV APP_VERSION=v1
EXPOSE 8080

CMD ["sh", "-c", "exec nc -lk -p \"${PORT:-8080}\" -e /app/handler.sh"]
