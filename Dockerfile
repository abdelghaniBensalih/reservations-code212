FROM eclipse-temurin:17-jre

WORKDIR /app
ENV SERVER_ADDRESS=0.0.0.0
EXPOSE 8080

COPY target/reservations-1.0.0.jar /app/reservations.jar

ENTRYPOINT ["java", "-jar", "/app/reservations.jar", "8080"]
