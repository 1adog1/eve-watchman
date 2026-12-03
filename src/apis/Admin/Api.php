<?php

    namespace Ridley\Apis\Admin;

    use Ridley\Core\Exceptions\UserInputException;

    class Api implements \Ridley\Interfaces\Api {

        private $availableRoles = [];
        private $databaseConnection;
        private $logger;
        private $configVariables;
        private $versionVariables;
        private $characterStats;
        private $userAuthorization;
        private $esiHandler;

        public function __construct(
            private \Ridley\Core\Dependencies\DependencyManager $dependencies
        ) {

            $this->databaseConnection = $this->dependencies->get("Database");
            $this->logger = $this->dependencies->get("Logging");
            $this->configVariables = $this->dependencies->get("Configuration Variables");
            $this->versionVariables = $this->dependencies->get("Version Variables");
            $this->characterStats = $this->dependencies->get("Character Stats");
            $this->userAuthorization = $this->dependencies->get("Authorization Control");

            $this->esiHandler = new \Ridley\Objects\ESI\Handler(
                $this->databaseConnection,
                $this->versionVariables,
                $this->userAuthorization->getAccessToken("Default", $this->characterStats["Character ID"])
            );

            require __DIR__ . "/../../registers/accessRoles.php";

            if (isset($_POST["Action"])) {

                if (
                    $_POST["Action"] == "Search"
                    and isset($_POST["Type"])
                    and isset($_POST["Term"])
                    and isset($_POST["Strict"])
                    and in_array($_POST["Strict"], ["true", "false"], true)
                ){

                    $this->getSearchResults($_POST["Type"], $_POST["Term"], $_POST["Strict"]);

                }
                elseif (
                    $_POST["Action"] == "Add_Group"
                    and isset($_POST["Type"])
                    and isset($_POST["ID"])
                    and isset($_POST["Name"])
                ){

                    $this->addGroup($_POST["Type"], $_POST["ID"], $_POST["Name"]);

                }
                elseif (
                    $_POST["Action"] == "Remove_Group"
                    and isset($_POST["Type"])
                    and isset($_POST["ID"])
                ){

                    $this->removeGroup($_POST["Type"], $_POST["ID"]);

                }
                elseif (
                    $_POST["Action"] == "Update_Group"
                    and isset($_POST["Type"])
                    and isset($_POST["ID"])
                    and isset($_POST["Change"])
                    and isset($_POST["Role"])
                ){

                    $this->updateGroup($_POST["Type"], $_POST["ID"], $_POST["Change"], $_POST["Role"]);

                }
                else {

                    throw new UserInputException(
                        inputs: ["Action", "Secondary Arguments"], 
                        expected_values: ["A valid action command", "The action's arguments"], 
                        hard_coded_inputs: true,
                        value_missing: true
                    );

                }

            }
            else {

                throw new UserInputException(
                    inputs: "Action", 
                    expected_values: "An action command", 
                    hard_coded_inputs: true,
                    value_missing: true
                );

            }

        }

        private function registerRole(string $newRole) {

            $this->availableRoles[] = $newRole;

        }

        private function checkGroupExists($type, $id) {

            $checkQuery = $this->databaseConnection->prepare("SELECT id FROM access WHERE type=:type AND id=:id");
            $checkQuery->bindParam(":type", $type);
            $checkQuery->bindParam(":id", $id, \PDO::PARAM_INT);
            $checkQuery->execute();
            $checkData = $checkQuery->fetch();

            return !empty($checkData);

        }

        private function checkEntityExists($type, $id, $name) {

            $namesCall = $this->esiHandler->call(method: "POST", endpoint: "/universe/names", body: [$id], retries: 1);

            if ($namesCall["Success"]) {

                foreach ($namesCall["Data"] as $eachName) {

                    if ($eachName["category"] === strtolower($type) and $eachName["id"] === (int)$id and $eachName["name"] === htmlspecialchars_decode($name)) {

                        return true;

                    }

                }

                return false;

            }
            else {

                return false;

            }

        }

        private function getNamesFromIDs($ids, $type) {

            $namesCall = $this->esiHandler->call(method: "POST", endpoint: "/universe/names", body: $ids, retries: 1);

            if ($namesCall["Success"]) {

                foreach ($namesCall["Data"] as $eachName) {

                    if ($eachName["category"] == $type) {

                        $nameCombinations[$eachName["id"]] = htmlspecialchars($eachName["name"]);

                    }

                }

                return $nameCombinations;

            }
            else {

                return false;

            }

        }

        private function getSearchResults($type, $term, $strict) {

            $approvedTypes = ["Character", "Corporation", "Alliance"];

            if (in_array($type, $approvedTypes)) {

                if ($term !== "") {

                    $searchCall = $this->esiHandler->call(
                        method: "GET", 
                        endpoint: "/characters/{character_id}/search",
                        character_id: $this->characterStats["Character ID"],
                        categories: [strtolower($type)],
                        search: $term,
                        strict: $strict,
                        retries: 1
                    );

                    if ($searchCall["Success"]) {

                        if (!empty($searchCall["Data"])) {

                            $combinedData = $this->getNamesFromIDs(array_slice($searchCall["Data"][strtolower($type)], 0, 1000), strtolower($type));

                            if ($combinedData !== false) {

                                $searchResults = [
                                    "Type" => $type,
                                    "Entities" => $combinedData
                                ];

                                echo json_encode($searchResults);

                            }
                            else {

                                header($_SERVER["SERVER_PROTOCOL"] . " 500 Internal Server Error");
                                throw new \Exception("A valid list of IDs from a search failed to convert to names.", 12001);

                            }

                        }
                        else {

                            header($_SERVER["SERVER_PROTOCOL"] . " 404 Not Found");

                        }

                    }
                    else {

                        header($_SERVER["SERVER_PROTOCOL"] . " 404 Not Found");

                    }

                }
                else {

                    throw new UserInputException(
                        inputs: "Term", 
                        expected_values: "A search term", 
                        value_missing: true
                    );
                    
                }

            }
            else {

                throw new UserInputException(
                    inputs: "Type", 
                    expected_values: "A valid type of entity to search for", 
                    hard_coded_inputs: true,
                    value_missing: true
                );

            }

        }

        private function addGroup($type, $id, $name) {

            if ($this->checkEntityExists($type, $id, $name)) {

                if (!$this->checkGroupExists($type, $id)) {

                    $creationQuery = $this->databaseConnection->prepare("INSERT INTO access (type, id, name, roles) VALUES (:type, :id, :name, :roles)");
                    $creationQuery->bindParam(":type", $type);
                    $creationQuery->bindParam(":id", $id, \PDO::PARAM_INT);
                    $creationQuery->bindParam(":name", $name);
                    $creationQuery->bindValue(":roles", json_encode([]));
                    $creationQuery->execute();

                    $this->logger->make_log_entry(logType: "Access Group Created", logDetails: "Created " . $type . " Group " . $name . " with ID " . $id . ".");

                    $addedGroup = new \Ridley\Objects\Admin\Groups\Eve($this->dependencies, $id, $name, $type);
                    $addedGroup->renderAccessPanel();

                }
                else {

                    throw new UserInputException(
                        inputs: "Type / ID Combination", 
                        expected_values: "A type and id combination not already in the database", 
                        hard_coded_inputs: true
                    );

                }

            }
            else {
                
                throw new UserInputException(
                    inputs: ["Type", "ID", "Name"], 
                    expected_values: ["A valid type of entity to add", "A valid entity id", "The name matching the id"], 
                    hard_coded_inputs: true
                );

            }

        }

        private function removeGroup($type, $id) {

            if ($this->checkGroupExists($type, $id)) {

                $deletionQuery = $this->databaseConnection->prepare("DELETE FROM access WHERE type=:type AND id=:id");
                $deletionQuery->bindParam(":type", $type);
                $deletionQuery->bindParam(":id", $id, \PDO::PARAM_INT);
                $deletionQuery->execute();

                $this->logger->make_log_entry(logType: "Access Group Deleted", logDetails: "Deleted " . $type . " Group with ID " . $id . ".");

                echo json_encode(["Status" => "Success"]);

            }
            else {

                throw new UserInputException(
                    inputs: ["Type", "ID"], 
                    expected_values: ["A valid type of group to remove", "A valid group id"], 
                    hard_coded_inputs: true
                );

            }

        }

        private function updateGroup($type, $id, $change, $role) {

            if (in_array($role, $this->availableRoles)) {

                $checkQuery = $this->databaseConnection->prepare("SELECT * FROM access WHERE type=:type AND id=:id");
                $checkQuery->bindParam(":type", $type);
                $checkQuery->bindParam(":id", $id, \PDO::PARAM_INT);
                $checkQuery->execute();
                $checkData = $checkQuery->fetch();

                if (!empty($checkData)) {

                    $oldRoles = array_unique(json_decode($checkData["roles"]));

                    switch ($change) {
                        case "Added":

                            $oldRoles[] = $role;
                            break;

                        case "Removed":

                            $searchKey = array_search($role, $oldRoles);
                            if ($searchKey !== false) {
                                unset($oldRoles[$searchKey]);
                            }
                            break;

                        default:

                            throw new UserInputException(
                                inputs: "Change", 
                                expected_values: "Added or Removed", 
                                hard_coded_inputs: true
                            );

                    }

                    $newRoles = array_unique(array_values($oldRoles));

                    $updateQuery = $this->databaseConnection->prepare("UPDATE access SET roles=:roles WHERE type=:type AND id=:id");
                    $updateQuery->bindValue(":roles", json_encode($newRoles));
                    $updateQuery->bindParam(":type", $type);
                    $updateQuery->bindParam(":id", $id, \PDO::PARAM_INT);
                    $updateQuery->execute();

                    $this->logger->make_log_entry(logType: "Access Group Updated", logDetails: $type . " Group with ID " . $id . " - " . $role . " Role " . $change);

                    echo json_encode(["Status" => "Success"]);

                }
                else {

                    throw new UserInputException(
                        inputs: ["Type", "ID"], 
                        expected_values: ["A valid type of group", "A valid group id"], 
                        hard_coded_inputs: true
                    );

                }

            }
            else {

                throw new UserInputException(
                    inputs: "Role", 
                    expected_values: "A valid role", 
                    hard_coded_inputs: true
                );

            }

        }

    }

?>
