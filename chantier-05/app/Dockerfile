FROM eclipse-temurin:17-jre
WORKDIR /app

ARG APP_VERSION=v2
ARG APP_VARIANT=healthy
ARG ARTIFICIAL_LATENCY_MS=0

ENV SERVER_ADDRESS=0.0.0.0 \
    SERVER_PORT=8080 \
    APP_VERSION=${APP_VERSION} \
    APP_VARIANT=${APP_VARIANT} \
    ARTIFICIAL_LATENCY_MS=${ARTIFICIAL_LATENCY_MS}

LABEL org.opencontainers.image.title="code212-reservations-chantier-05" \
      ma.uca.code212.version="${APP_VERSION}" \
      ma.uca.code212.variant="${APP_VARIANT}"

EXPOSE 8080

COPY target/reservations-1.0.0.jar /app/reservations.jar
COPY chantier-05/app/build/classes/ /app/classes/

ENTRYPOINT ["java", "-cp", "/app/classes:/app/reservations.jar", "ma.uca.code212.canary.ProgressiveDeliveryApplication", "8080"]
