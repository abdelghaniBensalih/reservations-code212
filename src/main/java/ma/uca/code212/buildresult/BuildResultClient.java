package ma.uca.code212.buildresult;

import com.fasterxml.jackson.databind.ObjectMapper;
import java.io.IOException;
import java.net.URI;
import java.net.URLEncoder;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.nio.charset.StandardCharsets;
import java.time.Duration;
import java.util.Objects;

public final class BuildResultClient {
    private final URI baseUri;
    private final HttpClient httpClient;
    private final ObjectMapper objectMapper;

    public BuildResultClient(String baseUrl) {
        this(baseUrl, HttpClient.newHttpClient(), new ObjectMapper());
    }

    BuildResultClient(String baseUrl, HttpClient httpClient, ObjectMapper objectMapper) {
        String normalizedBaseUrl = Objects.requireNonNull(baseUrl, "L'URL est obligatoire")
            .replaceAll("/+$", "");
        this.baseUri = URI.create(normalizedBaseUrl);
        this.httpClient = Objects.requireNonNull(httpClient);
        this.objectMapper = Objects.requireNonNull(objectMapper);
    }

    public BuildResult getBuildResult(String commit, int buildNumber)
        throws IOException, InterruptedException {
        if (commit == null || commit.isBlank()) {
            throw new IllegalArgumentException("Le commit est obligatoire");
        }
        if (buildNumber < 1) {
            throw new IllegalArgumentException("Le numéro de build doit être positif");
        }
        String encodedCommit = URLEncoder.encode(commit, StandardCharsets.UTF_8);
        URI requestUri = URI.create(baseUri + "/build-result?commit=" + encodedCommit
            + "&buildNumber=" + buildNumber);
        HttpRequest request = HttpRequest.newBuilder(requestUri)
            .timeout(Duration.ofSeconds(5))
            .header("Accept", "application/json")
            .GET()
            .build();
        HttpResponse<String> response = httpClient.send(
            request, HttpResponse.BodyHandlers.ofString(StandardCharsets.UTF_8));
        if (response.statusCode() != 200) {
            throw new IOException("Le fournisseur a répondu avec le statut HTTP "
                + response.statusCode());
        }
        return objectMapper.readValue(response.body(), BuildResult.class);
    }
}