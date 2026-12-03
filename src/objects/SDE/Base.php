<?php

    namespace Ridley\Objects\SDE;

    use Ridley\Core\Exceptions\SDEException;

    class Base {

        protected $successCodes = [200];

        private function cleanupCache() {

            $currentTime = time();

            $deleteCacheEntries = $this->databaseConnection->prepare(
                "DELETE FROM 
                    sdecache 
                WHERE 
                    expiration <= :current_time 
                    OR (
                        sde_release != 'latest'
                        AND sde_release != :current_release
                    )"
            );
            $deleteCacheEntries->bindParam(":current_time", $currentTime);
            $deleteCacheEntries->bindParam(":current_release", $this->specRelease);
            $deleteCacheEntries->execute();

        }

        private function checkCache(string $path, string $release) {

            $cacheRequest = $this->databaseConnection->prepare("SELECT response FROM sdecache WHERE path=:path AND sde_release=:sde_release AND expiration > :currenttime");
            $cacheRequest->bindParam(":path", $path);
            $cacheRequest->bindParam(":sde_release", $release);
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

                throw new SDEException("Failed to query SDE Cache.", 1001);

            }

        }

        private function populateCache(string $path, string $release, array $response, int $expires) {

            $response_to_save = json_encode($response, JSON_UNESCAPED_SLASHES);

            $insertSession = $this->databaseConnection->prepare("REPLACE INTO sdecache (path, sde_release, expiration, response) VALUES (:path, :sde_release, :expiration, :response)");
            $insertSession->bindParam(":path", $path);
            $insertSession->bindParam(":sde_release", $release);
            $insertSession->bindValue(":expiration", $expires); 
            $insertSession->bindParam(":response", $response_to_save);

            $insertSession->execute();

        }

        private function buildContext() {

            $context = [
                "http" => [
                    "ignore_errors" => true,
                    "header" => [
                        "accept: application/json",
                        "X-User-Agent: " . $this->userAgent
                    ],
                    "method" => "GET"
                ]
            ];

            return $context;

        }

        private function parseHeaders(array $headerList) {

            $parsedHeaders = ["Status Code" => null, "Headers" => []];

            foreach ($headerList as $eachHeader) {

                // Handles redirects, only showing the final headers
                if (str_starts_with($eachHeader, "HTTP/")) {
                    $parsedHeaders["Status Code"] = (int)(explode(" ", $eachHeader)[1]);
                    $parsedHeaders["Headers"] = [];
                    continue;
                }

                $splitHeader = explode(": ", $eachHeader, 2);
                $headerTitle = $splitHeader[0];
                $headerData = $splitHeader[1];

                $parsedHeaders["Headers"][$headerTitle] = $headerData;

            }

            return $parsedHeaders;

        }

        protected function makeRequest(
            string $path,
            string $release,
            int $expiration,
            int $retries,
        ) {

            $responseData = ["Success" => false, "Data Type" => null, "Data" => [], "Status Code" => null, "Headers" => null];

            // We need the current release to remove data from old releases, so we can't do that until we have the spec.
            if (isset($this->specRelease)) {
                $this->cleanupCache();
            }

            $cacheCheck = $this->checkCache(
                $path,
                $release
            );

            if ($cacheCheck !== false) {

                $responseData = $cacheCheck;

                return $responseData;

            }
            else {

                for ($remainingRetries = $retries; $remainingRetries >= 0; $remainingRetries--) {

                    $requestContext = stream_context_create(
                        $this->buildContext()
                    );

                    $url = $this->sdeURL . $release . $path;

                    $request = file_get_contents(
                        filename: $url,
                        context: $requestContext
                    );

                    $responseHeaders = $this->parseHeaders($http_response_header);
                    $responseData["Status Code"] = $responseHeaders["Status Code"];
                    $responseData["Headers"] = $responseHeaders["Headers"];

                    if (in_array($responseData["Status Code"], $this->successCodes)) {

                        $responseData["Success"] = true;

                        // Check for encoding
                        $workingData = (
                            isset($responseData["Headers"]["Content-Encoding"]) 
                            and $responseData["Headers"]["Content-Encoding"] == "gzip"
                        ) ? gzdecode($request) : $request;

                        // Standard JSON - We just need to parse it
                        if (str_ends_with($path, ".json") or str_ends_with($path, "/")) {

                            try {
                                $responseData["Data"] = json_decode(
                                    json: $workingData, 
                                    associative: true,
                                    flags: JSON_THROW_ON_ERROR
                                );
                            }
                            catch (\Exception $error) {}
                            $responseData["Data Type"] = "JSON";

                        }
                        // JSONL - We need to parse it line-by-line
                        elseif (str_ends_with($path, ".jsonl")) {

                            $responseData["Data"] = [];

                            $splitJSONL = explode("\n", $workingData);

                            foreach ($splitJSONL as $eachLine) {

                                try {
                                    $responseData["Data"][] = json_decode(
                                        json: $eachLine, 
                                        associative: true,
                                        flags: JSON_THROW_ON_ERROR
                                    );
                                }
                                catch (\Exception $error) {}

                            }

                            $responseData["Data Type"] = "JSON";

                        }
                        // Simple string - Dump it
                        elseif (
                            isset($responseData["Headers"]["Content-Type"]) 
                            and str_starts_with($responseData["Headers"]["Content-Type"], "text/plain")
                        ) {

                            $responseData["Data"] = $workingData;
                            $responseData["Data Type"] = "String";

                        }
                        // Binary data - Dump it as Base64
                        else {

                            $responseData["Data"] = base64_encode($workingData);
                            $responseData["Data Type"] = "Base64-Encoded Binary";

                        }

                        if ($this->cacheResponses) {
                            $this->populateCache(
                                $path,
                                $release,
                                $responseData,
                                $expiration
                            );
                        }

                        return $responseData;

                    }
                    elseif ($remainingRetries <= 0) {

                        $responseData["Success"] = false;

                        try {
                            $responseData["Data"] = json_decode(
                                json: $request, 
                                associative: true,
                                flags: JSON_THROW_ON_ERROR
                            );
                            $responseData["Data Type"] = "JSON";
                        }
                        catch (\Exception $error) {}

                        return $responseData;

                    }

                }

            }

        }

    }

?>