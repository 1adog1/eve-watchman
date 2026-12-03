<?php

    namespace Ridley\Objects\ESI;

    use Ridley\Core\Exceptions\ESIException;

    class Base {

        protected $compatibilityDate = "2026-11-30";

        private function hashRequest(string $url, string $method, ?array $payload, ?string $accessToken) {

            $hashingArray = [
                "URL" => $url,
                "Method" => $method,
                "Payload" => $payload,
                "Subject" => $this->unpackAccessToken($accessToken)["Payload"]["sub"] ?? null
            ];

            return hash("sha256", json_encode($hashingArray, JSON_UNESCAPED_SLASHES));

        }

        private function unpackAccessToken(?string $accessToken) {

            if (isset($accessToken)) {

                $accessArray = explode(".", $accessToken);
                $accessHeader = json_decode(base64_decode($accessArray[0]), true);
                $accessPayload = json_decode(base64_decode($accessArray[1]), true);
                $accessSignature = $accessArray[2];

            }

            return [
                "Token" => $accessToken ?? null,
                "Header" => $accessHeader ?? null,
                "Payload" => $accessPayload ?? null,
                "Signature" => $accessSignature ?? null
            ];

        }

        private function cleanupCache() {

            $currentTime = time();

            $deleteCacheEntries = $this->databaseConnection->prepare("DELETE FROM esicache WHERE expiration <= :current_time");
            $deleteCacheEntries->bindParam(":current_time", $currentTime);
            $deleteCacheEntries->execute();

        }

        private function checkCache(string $endpoint, string $hash) {

            $cacheRequest = $this->databaseConnection->prepare("SELECT response FROM esicache WHERE endpoint=:endpoint AND hash=:hash AND expiration > :currenttime");
            $cacheRequest->bindParam(":endpoint", $endpoint);
            $cacheRequest->bindParam(":hash", $hash);
            $cacheRequest->bindValue(":currenttime", time());

            if ($cacheRequest->execute()) {

                $cacheData = $cacheRequest->fetch();

                if (!empty($cacheData)) {

                    return json_decode($cacheData["response"], true);

                }
                else {

                    return false;

                }

            }
            else {

                throw new ESIException("Failed to query ESI Cache.", 1001);

            }

        }

        private function populateCache(string $endpoint, string $hash, array $response, int $expires) {

            $response_to_save = json_encode($response, JSON_UNESCAPED_SLASHES);

            $insertSession = $this->databaseConnection->prepare("INSERT INTO esicache (endpoint, hash, expiration, response) VALUES (:endpoint, :hash, :expiration, :response)");
            $insertSession->bindParam(":endpoint", $endpoint);
            $insertSession->bindParam(":hash", $hash);
            $insertSession->bindParam(":expiration", $expires);
            $insertSession->bindParam(":response", $response_to_save);

            $insertSession->execute();

        }

        private function buildContext(string $method, ?array $payload, ?string $accessToken) {

            $context = [
                "http" => [
                    "ignore_errors" => true,
                    "header" => [
                        "accept: application/json",
                        "X-Compatibility-Date: " . $this->compatibilityDate,
                        "X-User-Agent: " . $this->userAgent
                    ],
                    "method" => $method
                ]
            ];

            if (!empty($payload)) {
                $context["http"]["header"][] = "Content-Type: application/json";
                $context["http"]["content"] = json_encode($payload);
            }
            if (!empty($accessToken)) {
                $context["http"]["header"][] = ("Authorization: Bearer " . $accessToken);
            }

            return $context;

        }

        private function parseHeaders(array $headerList) {

            $statusCode = (int)(explode(" ", $headerList[0])[1]);

            $parsedHeaders = ["Status Code" => $statusCode, "Headers" => []];

            foreach (array_slice($headerList, 1) as $eachHeader) {

                $splitHeader = explode(": ", $eachHeader, 2);
                $headerTitle = $splitHeader[0];
                $headerData = $splitHeader[1];

                $parsedHeaders["Headers"][$headerTitle] = $headerData;

            }

            return $parsedHeaders;

        }

        private function determineCacheExpiry(array $responseHeaders, string $cacheMethod, ?int $cacheTTL) {

            // Prioritize the Cache-Control header if it exists
            if (isset($responseHeaders["Cache-Control"])) {

                $rawCacheDirectives = explode(", ", $responseHeaders["Cache-Control"]);
                $cacheDirectives = [];

                foreach ($rawCacheDirectives as $eachDirective) {
    
                    $directiveParts = explode("=", $eachDirective, 2);
                    $cacheDirectives[$directiveParts[0]] = $directiveParts[1] ?? null;

                }

                if (!empty(array_intersect(["no-store", "no-cache"], array_keys($cacheDirectives)))) {
                    return 0;
                }

                if (isset($responseHeaders["Date"]) and isset($cacheDirectives["max-age"])) {
                    return strtotime($responseHeaders["Date"]) + (int)$cacheDirectives["max-age"];
                }

            }

            // Fallback to the Expires header if it exists
            if (isset($responseHeaders["Expires"])) {
                return strtotime($responseHeaders["Expires"]);
            }

            // Finally fallback to our spec-defined cache methods
            switch ($cacheMethod) {
                case "None":
                    return 0;
                case "Daily":
                    return time() + ((86400 + 43200 - (time() % 86400)) % 86400);   // Next instance of 12:00 UTC
                case "TTL":
                    return time() + $cacheTTL;
                default:
                    return 0;
            }

        }

        protected function makeRequest(
            string $method,
            string $endpoint,
            string $url,
            ?array $payload,
            ?string $accessToken,
            array $statusCodes,
            string $cacheMethod,
            ?int $cacheTTL,
            int $retries,
        ) {

            $responseData = ["Success" => false, "Data" => [], "Status Code" => null, "Headers" => null];

            $this->cleanupCache();

            $cacheCheck = $this->checkCache(
                $endpoint,
                $this->hashRequest($url, $method, $payload, $accessToken)
            );

            if ($cacheCheck !== false) {

                $responseData = $cacheCheck;

                return $responseData;

            }
            else {

                for ($remainingRetries = $retries; $remainingRetries >= 0; $remainingRetries--) {

                    $requestContext = stream_context_create(
                        $this->buildContext($method, $payload, $accessToken)
                    );

                    $request = file_get_contents(
                        filename: $url,
                        context: $requestContext
                    );

                    $responseHeaders = $this->parseHeaders($http_response_header);
                    $responseData["Status Code"] = $responseHeaders["Status Code"];
                    $responseData["Headers"] = $responseHeaders["Headers"];

                    if (isset($statusCodes[$responseData["Status Code"]])) {

                        $responseData["Success"] = true;

                        if ($statusCodes[$responseData["Status Code"]]["Expect Content"]) {

                            try {
                                $responseData["Data"] = json_decode(
                                    json: $request, 
                                    associative: true,
                                    flags: JSON_THROW_ON_ERROR
                                );
                            }
                            catch (\Exception $error) {}

                            $cacheExpiry = $this->determineCacheExpiry($responseHeaders["Headers"], $cacheMethod, $cacheTTL);

                            if ($cacheExpiry > 0) {

                                $this->populateCache(
                                    $endpoint,
                                    $this->hashRequest($url, $method, $payload, $accessToken),
                                    $responseData,
                                    $cacheExpiry
                                );

                            }

                        }

                        return $responseData;

                    }
                    elseif ($remainingRetries <= 0) {

                        $responseData["Success"] = false;

                        if ($statusCodes["default"]["Expect Content"]) {

                            try {
                                $responseData["Data"] = json_decode(
                                    json: $request, 
                                    associative: true,
                                    flags: JSON_THROW_ON_ERROR
                                );
                            }
                            catch (\Exception $error) {}

                        }

                        return $responseData;

                    }

                }

            }

        }

    }

?>
