package ma.uca.code212.buildresult;

import au.com.dius.pact.consumer.MockServer;
import au.com.dius.pact.consumer.dsl.PactDslJsonBody;
import au.com.dius.pact.consumer.dsl.PactDslWithProvider;
import au.com.dius.pact.consumer.junit5.PactConsumerTestExt;
import au.com.dius.pact.consumer.junit5.PactTestFor;
import au.com.dius.pact.core.model.PactSpecVersion;
import au.com.dius.pact.core.model.RequestResponsePact;
import au.com.dius.pact.core.model.annotations.Pact;
import java.io.IOException;
import java.util.Map;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;

import static org.junit.jupiter.api.Assertions.assertEquals;

@ExtendWith(PactConsumerTestExt.class)
class BuildResultConsumerPactTest {
    private static final String COMMIT = "a".repeat(40);
    private static final int BUILD_NUMBER = 42;

    @Pact(consumer = "submission-service")
    RequestResponsePact buildResultContract(PactDslWithProvider builder) {
        return builder
            .given("a build result exists")
            .uponReceiving("a request for the result of a specific build")
            .path("/build-result")
            .query("commit=" + COMMIT + "&buildNumber=" + BUILD_NUMBER)
            .method("GET")
            .willRespondWith()
            .status(200)
            .headers(Map.of("Content-Type", "application/json"))
            .body(new PactDslJsonBody()
                .stringValue("commit", COMMIT)
                .integerType("buildNumber", BUILD_NUMBER)
                .booleanType("passed", true))
            .toPact();
    }

    @Test
    @PactTestFor(
        providerName = "build-result-provider",
        pactVersion = PactSpecVersion.V3
    )
    void consumesBuildResult(MockServer mockServer) throws IOException, InterruptedException {
        var client = new BuildResultClient(mockServer.getUrl());

        assertEquals(new BuildResult(COMMIT, BUILD_NUMBER, true),
            client.getBuildResult(COMMIT, BUILD_NUMBER));
    }
}