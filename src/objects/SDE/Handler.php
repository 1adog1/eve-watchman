<?php

    namespace Ridley\Objects\SDE;

    use Ridley\Core\Exceptions\SDEException;

    class Handler extends Base {

        protected $sdeURL = "https://sde.evetech.net/tranquility/";
        protected $specExpiration;
        protected $secondaryExpiration;
        protected $userAgent;
        protected $specRelease;
        protected $tables = [];
        protected $approvedExtensions = [".fb", ".fbs", ".bfbs", ".schema.json", ".jsonl"];

        public function __construct(
            protected $databaseConnection,
            protected $versionVariables,
            protected $cacheResponses = true
        ) {

            // This value determines how often a new release is checked for
            $this->specExpiration = (time() + ((86400 + 43200 - (time() % 86400)) % 86400));    // Next instance of 12:00 UTC
            // The cache is automatically cleared when a new release is found.
            // This value serves as a secondary expiry to help keep database usage down.
            $this->secondaryExpiration = (time() + (86400 * 7));    // 7 Days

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

            $specRequest = $this->makeRequest(
                path: "/", 
                release: "latest", 
                expiration: $this->specExpiration, 
                retries: 1
            );

            if ($specRequest["Success"]) {

                $this->specRelease = $specRequest["Data"]["release"];

                foreach ($specRequest["Data"]["tables"] as $eachTable => $eachTableData) {

                    $this->tables[] = $eachTable;

                }

            }

        }

        /*
            $table: The name of the SDE table
            $extension: 
                .fb:            The full flatbuffers binary export of the table
                .fbs:           The IDL flatbuffers schema for the table
                .bfbs:          The binary flatbuffers schema for the table
                .schema.json:   The JSON schema for the table
                .jsonl:         The full jsonl export of the table
            $record: The key of the record to query. $extension is ignored when this value is specified; all records are returned in JSON format.
            $retries: The integer number of retries to attempt in the event of an error.
        */
        public function call(string $table, ?string $extension = null, ?string $record = null, int $retries = 0) {

            if (in_array($table, $this->tables)) {

                if (!is_null($record) or in_array($extension, $this->approvedExtensions)) {

                    $path = "/" . $table . (!is_null($record) ? ("/" . $record . ".json") : $extension);

                    return $this->makeRequest(
                        path: $path,
                        release: $this->specRelease,
                        expiration: $this->secondaryExpiration,
                        retries: $retries
                    );

                }
                else {
                    throw new SDEException("The requested extension '" . $extension . "' is not valid.", 1101);
                }

            }
            else {
                throw new SDEException("The requested table '" . $table . "' is not registered.", 1102);
            }

        }

    }

?>