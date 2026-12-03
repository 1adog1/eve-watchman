<?php

    namespace Ridley\Objects\ESI;

    use Ridley\Core\Exceptions\ESIException;

    enum CacheMethod: string {
        case NONE = "None";
        case TTL = "TTL";
        case DAILY = "Daily";
    }
    
    class Handler extends Base {

        protected $esiURL = "https://esi.evetech.net";
        protected $userAgent;
        protected $methodList = [];

        function __construct(
            protected $databaseConnection,
            protected $versionVariables,
            protected $accessToken = null,
            protected $alwaysPassAccessToken = false,
            $compatibilityDate = null
        ) {

            if (!is_null($compatibilityDate)) {
                $this->compatibilityDate = $compatibilityDate;
            }

            $this->buildUserAgent();
            $this->buildSpec();

        }

        private function buildUserAgent() {

            if (!empty($this->versionVariables["App Name"])) {

                $this->userAgent = (
                    $this->versionVariables["App Name"] . "/" . $this->versionVariables["App Version"]
                    . " (" . $this->versionVariables["Client Contact Info"] . "; +" . $this->versionVariables["App Github"] . ") "
                    . "Project-Overhaul/" . $this->versionVariables["Overhaul Version"]
                    . " (+" . $this->versionVariables["Overhaul Github"] . ")"
                );

            }
            else {

                $this->userAgent = (
                    "Project-Overhaul/" . $this->versionVariables["Overhaul Version"]
                    . " (" . $this->versionVariables["Client Contact Info"] . "; +" . $this->versionVariables["Overhaul Github"] . ") "
                );

            }

        }

        private function buildSpec() {

            $openAPIRequest = $this->makeRequest(
                method: "GET",
                endpoint: "/meta/openapi.json",
                url: ($this->esiURL . "/meta/openapi.json"),
                payload: null,
                accessToken: null,
                statusCodes: [200 => ["Code" => 200, "Expect Content" => true]],
                cacheMethod: "Daily", // Cache until the next instance of 12:00 UTC
                cacheTTL: null,
                retries: 1
            );

            if ($openAPIRequest["Success"]) {
        
                foreach ($openAPIRequest["Data"]["paths"] as $endpoint => $endpointMethods) {

                    foreach ($endpointMethods as $method => $methodDetails) {

                        $arguments = [];
                        $requiredArguments = [];
                        $statusCodes = [];

                        // Defined parameters
                        if (isset($methodDetails["parameters"])) {

                            foreach ($methodDetails["parameters"] as $parameter) {

                                // Ignore parameters that are references to other definitions in the OpenAPI spec, we'll handle these manually
                                if (!isset($parameter["\$ref"])) {

                                    $arguments[$parameter["name"]] = [
                                        "Name" => $parameter["name"],
                                        "In" => $parameter["in"],
                                        "Is Array" => (isset($parameter["schema"]["type"]) and $parameter["schema"]["type"] == "array"),
                                        "Required" => (isset($parameter["required"]) ? $parameter["required"] : false)
                                    ];

                                    if ($arguments[$parameter["name"]]["Required"]) {
                                        $requiredArguments[] = $parameter["name"];
                                    }

                                }

                            }

                        }

                        // Request body (if applicable)
                        if (isset($methodDetails["requestBody"])) {

                            $arguments["body"] = [
                                "Name" => "body",
                                "In" => "request_body",
                                "Required" => (isset($methodDetails["requestBody"]["required"]) ? $methodDetails["requestBody"]["required"] : false)
                            ];

                            if ($arguments["body"]["Required"]) {
                                $requiredArguments[] = "body";
                            }

                        }

                        // Success codes
                        foreach ($methodDetails["responses"] as $responseCode => $responseDetails) {

                            $statusCodes[$responseCode] = [
                                "Code" => $responseCode,
                                "Expect Content" => isset($responseDetails["content"])
                            ];

                        }

                        // Spec-Defined Caching Behavior
                        if (isset($methodDetails["x-client-cache-ttl"])) {
                            $cacheMethod = CacheMethod::TTL;
                            $cacheTTL = $methodDetails["x-client-cache-ttl"];
                        }
                        elseif (str_contains($methodDetails["description"], "This route expires daily")) {
                            $cacheMethod = CacheMethod::DAILY;
                            $cacheTTL = null;
                        }
                        else {
                            $cacheMethod = CacheMethod::NONE;
                            $cacheTTL = null;
                        }

                        // Manually defining cache behavior for certain endpoints that don't have it defined in the OpenAPI spec
                        if (
                            in_array($endpoint, [
                                "/universe/names", 
                                "/universe/ids",
                                "/characters/{character_id}/assets/locations",
                                "/characters/{character_id}/assets/names",
                                "/corporations/{corporation_id}/assets/locations",
                                "/corporations/{corporation_id}/assets/names",
                                "/route/{origin_system_id}/{destination_system_id}"
                            ]) 
                            and $cacheMethod === CacheMethod::NONE
                        ) {
                            $cacheMethod = CacheMethod::TTL;
                            $cacheTTL = 3600;
                        }

                        $this->register(
                            requestMethod: strtoupper($method),
                            endpoint: $endpoint,
                            arguments: $arguments,
                            requiredArguments: $requiredArguments,
                            authenticated: isset($methodDetails["security"]),
                            statusCodes: $statusCodes,
                            cacheMethod: $cacheMethod,
                            cacheTTL: $cacheTTL
                        );

                    }

                }

            }
            else {

                throw new ESIException("Failed to retrieve the ESI OpenAPI specification.", 1100);
            }

        }

        private function register(
            string $requestMethod,
            string $endpoint,
            array $arguments,
            array $requiredArguments,
            bool $authenticated,
            array $statusCodes,
            CacheMethod $cacheMethod,
            ?int $cacheTTL
        ) {

            if (!isset($this->methodList[$requestMethod])) {
    
                $this->methodList[$requestMethod] = [];

            }

            $this->methodList[$requestMethod][$endpoint] = [
                "Method" => $requestMethod,
                "Endpoint" => $endpoint, 
                "Required Arguments" => $requiredArguments,
                "Arguments" => $arguments,
                "Authenticated" => $authenticated,
                "Status Codes" => $statusCodes,
                "Cache Method" => $cacheMethod->value,
                "Cache TTL" => $cacheTTL
            ];

        }

        public function updateAccessToken(string $accessToken) {
            $this->accessToken = $accessToken;
        }
        
        /*
            $method: The HTTP method to use
            $endpoint: The ESI endpoint to use, define by the ESI specification
            ...$arguments: 
                Arguments should be named according to the ESI specification. 
                Arguments not in the ESI specification or defined here will not be used.
                Arrays should be passed for array-type arguments. 
                Request bodies should be passed to the $body argument as arrays.
                $retries can be passed to specify the integer number of retries to attempt in the event of an error.
        */
        public function call(string $method, string $endpoint, mixed ...$arguments) {
            
            $method = strtoupper($method);

            if (isset($this->methodList[$method][$endpoint])) {

                $endpointData = $this->methodList[$method][$endpoint];

                $missingRequirements = array_diff_key(
                    array_flip($endpointData["Required Arguments"]),
                    $arguments
                );

                if (empty($missingRequirements)) {

                    $url = $this->esiURL . $endpoint;
                    $queryParameters = [];

                    foreach ($arguments as $argumentName => $argumentValue) {

                        if (isset($endpointData["Arguments"][$argumentName])) {

                            $argumentDetails = $endpointData["Arguments"][$argumentName];

                            if ($argumentDetails["In"] == "path") {
                                $url = str_replace("{" . $argumentName . "}", urlencode($argumentValue), $url);
                            }
                            elseif ($argumentDetails["In"] == "query") {
                                $queryParameters[$argumentName] = ($argumentDetails["Is Array"] and is_array($argumentValue)) ? implode(",", $argumentValue) : $argumentValue;
                            }

                        }

                    }

                    if (!empty($queryParameters)) {
                        $url .= "?" . http_build_query($queryParameters);
                    }

                    return $this->makeRequest(
                        method: $method,
                        endpoint: $endpoint,
                        url: $url,
                        payload: (isset($arguments["body"]) ? $arguments["body"] : null),
                        accessToken: (($endpointData["Authenticated"] or $this->alwaysPassAccessToken) ? $this->accessToken : null),
                        statusCodes: $endpointData["Status Codes"],
                        cacheMethod: $endpointData["Cache Method"],
                        cacheTTL: $endpointData["Cache TTL"],
                        retries: (isset($arguments["retries"]) ? $arguments["retries"] : 0)
                    );

                }
                else {

                    throw new ESIException("Missing the required [" . implode(", ", array_keys($missingRequirements)) . "] argument(s) for the " . $endpoint . " " . $method . " endpoint.", 1101);

                }

            }
            else {

                throw new ESIException("The requested " . $endpoint . " " . $method . " endpoint is not registered.", 1102);

            }

        }

    }

?>
