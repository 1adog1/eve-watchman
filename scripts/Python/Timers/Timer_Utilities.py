from datetime import datetime, UTC

import ESI
import SDE

class TimerUtilities(object):

    # No I am not going to add a Pip dependency or dedicated algorithm just to generate planet numbers in FC's preferred format
    romanNumerals = [
        "I", "II", "III", "IV", "V", "VI", "VII", "VIII", "IX", "X", 
        "XI", "XII", "XIII", "XIV", "XV", "XVI", "XVII", "XVIII", "XIX", "XX", 
        "XXI", "XXII", "XXIII", "XXIV", "XXV", "XXVI", "XXVII", "XXVIII", "XXIX", "XXX", 
        "XXXI", "XXXII", "XXXIII", "XXXIV", "XXXV", "XXXVI", "XXXVII", "XXXVIII", "XXXIX", "XL", 
        "XLI", "XLII", "XLIII", "XLIV", "XLV", "XLVI", "XLVII", "XLVIII", "XLIX", "L", 
        "LI", "LII", "LIII", "LIV", "LV", "LVI", "LVII", "LVIII", "LIX", "LX", 
        "LXI", "LXII", "LXIII", "LXIV", "LXV", "LXVI", "LXVII", "LXVIII", "LXIX", "LXX", 
        "LXXI", "LXXII", "LXXIII", "LXXIV", "LXXV", "LXXVI", "LXXVII", "LXXVIII", "LXXIX", "LXXX", 
        "LXXXI", "LXXXII", "LXXXIII", "LXXXIV", "LXXXV", "LXXXVI", "LXXXVII", "LXXXVIII", "LXXXIX", "XC", 
        "XCI", "XCII", "XCIII", "XCIV", "XCV", "XCVI", "XCVII", "XCVIII", "XCIX", "C"
    ]
    language = "en"

    def __init__(self, database_connection, version_variables, access_token):

        self.ESIHandler = ESI.Handler(database_connection, version_variables, access_token)
        self.SDEHandler = SDE.Handler(database_connection, version_variables)

    def getCorporationAffiliation(self, corporationID):

        corporationData = {
            "Corporation ID": int(corporationID),
            "Corporation": None,
            "Corporation Ticker": None,
            "Alliance ID": None,
            "Alliance": None,
            "Alliance Ticker": None
        }

        corporationsCall = self.ESIHandler.call(method="GET", endpoint="/corporations/{corporation_id}", corporation_id=corporationID, retries=1)

        if corporationsCall["Success"]:

            corporationData["Corporation"] = corporationsCall["Data"]["name"]
            corporationData["Corporation Ticker"] = corporationsCall["Data"]["ticker"]

            if "alliance_id" in corporationsCall["Data"]:

                corporationData["Alliance ID"] = int(corporationsCall["Data"]["alliance_id"])

                alliancesCall = self.ESIHandler.call(method="GET", endpoint="/alliances/{alliance_id}", alliance_id=int(corporationsCall["Data"]["alliance_id"]), retries=1)

                if alliancesCall["Success"]:

                    corporationData["Alliance"] = alliancesCall["Data"]["name"]
                    corporationData["Alliance Ticker"] = alliancesCall["Data"]["ticker"]

                else:

                    raise RuntimeError("Alliance Call Failed")

        else:

            raise RuntimeError("Corporation Call Failed")

        return corporationData

    def getLocation(self, systemID, planetID = None):

        locationData = {
            "System": None,
            "Constellation": None,
            "Region": None,
            "Planet": None,
        }

        systemCall = self.SDEHandler.call(table="mapSolarSystems", record=int(systemID), retries=1)

        if systemCall["Success"]:

            locationData["System"] = systemCall["Data"]["name"][self.language]

        else:

            raise RuntimeError("System Call Failed")

        constellationCall = self.SDEHandler.call(table="mapConstellations", record=int(systemCall["Data"]["constellationID"]), retries=1)

        if constellationCall["Success"]:

            locationData["Constellation"] = constellationCall["Data"]["name"][self.language]

        else:

            raise RuntimeError("Constellation Call Failed")

        regionCall = self.SDEHandler.call(table="mapRegions", record=int(systemCall["Data"]["regionID"]), retries=1)

        if regionCall["Success"]:

            locationData["Region"] = regionCall["Data"]["name"][self.language]

        else:

            raise RuntimeError("Region Call Failed")

        if planetID is not None:

            planetCall = self.SDEHandler.call(table="mapPlanets", record=int(planetID), retries=1)

            if planetCall["Success"]:

                locationData["Planet"] = (
                    planetCall["Data"]["uniqueName"][self.language] 
                    if "uniqueName" in planetCall["Data"] 
                    else locationData["System"] + " " + self.romanNumerals[int(planetCall["Data"]["celestialIndex"]) - 1]
                )

            else:

                raise RuntimeError("Planet Call Failed")

        return locationData

    def getStructureName(self, structureID, structureTypeID, systemID, planetID = None):

        #Customs Offices / Gantries / Skyhooks
        if int(structureTypeID) in [2233, 3962, 81080]:

            locationData = self.getLocation(systemID, planetID)

            return locationData["Planet"]

        #Upwell Structures
        else:

            structureCall = self.ESIHandler.call(method="GET", endpoint="/universe/structures/{structure_id}", structure_id=int(structureID), retries=1)

            if structureCall["Success"]:

                structureName = structureCall["Data"]["name"]
                self.verified_owner = structureCall["Data"]["owner_id"]

                return "{name}".format(
                    name=structureName
                )

            else:

                return "Unknown Structure {id}".format(
                    id=structureID
                )

    def parseTimestamp(self, timestamp):

        #Eve notifications use both LDAP and Unix timestamps, we need to be able to work with both.
        if len(str(timestamp)) >= 17:

            unixTime = int((int(timestamp) / 10000000) - 11644473600)

        else:

            unixTime = int(timestamp)

        self.timer = unixTime
        return (datetime.fromtimestamp(unixTime, UTC).isoformat(timespec="seconds").split("+")[0] + "Z")
