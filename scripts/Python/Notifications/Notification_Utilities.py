from datetime import datetime, UTC

import ESI
import SDE

class NotificationUtilities(object):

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

    def getTypeName(self, typeID):

        typeCall = self.SDEHandler.call(table="types", record=int(typeID), retries=1)

        if typeCall["Success"]:

            return typeCall["Data"]["name"][self.language]

        else:

            return "Unknown Type {id}".format(id=typeID)

    def getSystemName(self, systemID):

        systemCall = self.SDEHandler.call(table="mapSolarSystems", record=int(systemID), retries=1)

        if systemCall["Success"]:

            return systemCall["Data"]["name"][self.language]

        else:

            return "Unknown System {id}".format(id=systemID)

    def getConstellationLink(self, constellationID):

        locationData = {
            "Constellation": None,
            "Region": None
        }

        constellationCall = self.SDEHandler.call(table="mapConstellations", record=int(constellationID), retries=1)

        if constellationCall["Success"]:

            locationData["Constellation"] = constellationCall["Data"]["name"][self.language]

            regionCall = self.SDEHandler.call(table="mapRegions", record=int(constellationCall["Data"]["regionID"]), retries=1)

            if regionCall["Success"]:

                locationData["Region"] = regionCall["Data"]["name"][self.language]

        if locationData["Constellation"] is not None and locationData["Region"] is not None:

            return self.makeLink(
                link="https://evemaps.dotlan.net/map/{region}/{constellation}".format(
                    region=locationData["Region"].replace(" ", "_"),
                    constellation=locationData["Constellation"].replace(" ", "_")
                ),
                text=locationData["Constellation"]
            )

        elif locationData["Constellation"] is None:
            
            return "Unknown Constellation {id}".format(id=constellationID)

        else:

            return locationData["Constellation"]

    def getCharacterAffiliation(self, characterID):

        characterData = {
            "Success": False,
            "ID": int(characterID),
            "Name": None,
            "Corporation ID": None,
            "Corporation": None,
            "Alliance ID": None,
            "Alliance": None
        }

        affiliationCall = self.ESIHandler.call(method="POST", endpoint="/characters/affiliation", body=[characterID], retries=1)

        if affiliationCall["Success"]:

            namesToCheck = []

            affiliationData = affiliationCall["Data"][0]

            namesToCheck.append(int(affiliationData["character_id"]))

            characterData["Corporation ID"] = int(affiliationData["corporation_id"])
            namesToCheck.append(int(affiliationData["corporation_id"]))

            if "alliance_id" in affiliationData:

                characterData["Alliance ID"] = int(affiliationData["alliance_id"])
                namesToCheck.append(int(affiliationData["alliance_id"]))

            namesCall = self.ESIHandler.call(method="POST", endpoint="/universe/names", body=namesToCheck, retries=1)

            if namesCall["Success"]:

                for eachName in namesCall["Data"]:

                    if eachName["category"] == "character":
                        characterData["Name"] = eachName["name"]
                    if eachName["category"] == "corporation":
                        characterData["Corporation"] = eachName["name"]
                    if eachName["category"] == "alliance":
                        characterData["Alliance"] = eachName["name"]

                characterData["Success"] = True

        return characterData

    def getCorporationAffiliation(self, corporationID):

        corporationData = {
            "Success": False,
            "Corporation ID": int(corporationID),
            "Corporation": None,
            "Alliance ID": None,
            "Alliance": None
        }

        corporationsCall = self.ESIHandler.call(method="GET", endpoint="/corporations/{corporation_id}", corporation_id=corporationID, retries=1)

        if corporationsCall["Success"]:

            corporationData["Corporation"] = corporationsCall["Data"]["name"]

            if "alliance_id" in corporationsCall["Data"]:

                corporationData["Alliance ID"] = int(corporationsCall["Data"]["alliance_id"])

                alliancesCall = self.ESIHandler.call(method="GET", endpoint="/alliances/{alliance_id}", alliance_id=int(corporationsCall["Data"]["alliance_id"]), retries=1)

                if alliancesCall["Success"]:

                    corporationData["Alliance"] = alliancesCall["Data"]["name"]

                    corporationData["Success"] = True

            else:

                corporationData["Success"] = True

        return corporationData

    def getLocationLink(self, systemID, planetID = None, moonID = None):

        locationData = {
            "System": None,
            "Constellation": None,
            "Region": None,
            "Planet": None,
            "Moon": None
        }

        systemCall = self.SDEHandler.call(table="mapSolarSystems", record=int(systemID), retries=1)

        if systemCall["Success"]:

            locationData["System"] = systemCall["Data"]["name"][self.language]

            constellationCall = self.SDEHandler.call(table="mapConstellations", record=int(systemCall["Data"]["constellationID"]), retries=1)

            if constellationCall["Success"]:

                locationData["Constellation"] = constellationCall["Data"]["name"][self.language]

            else:

                locationData["Constellation"] = "Unknown Constellation"

            regionCall = self.SDEHandler.call(table="mapRegions", record=int(systemCall["Data"]["regionID"]), retries=1)

            if regionCall["Success"]:

                locationData["Region"] = regionCall["Data"]["name"][self.language]

            else:
                
                locationData["Region"] = "Unknown Region"

        else:

            locationData["System"] = "Unknown System {id}".format(id=systemID)
            locationData["Constellation"] = "Unknown Constellation"
            locationData["Region"] = "Unknown Region"

        if moonID is not None:

            moonCall = self.SDEHandler.call(table="mapMoons", record=int(moonID), retries=1)

            if moonCall["Success"]:

                locationData["Moon"] = (
                    moonCall["Data"]["uniqueName"][self.language] 
                    if "uniqueName" in moonCall["Data"] 
                    else locationData["System"] + " " + self.romanNumerals[int(moonCall["Data"]["celestialIndex"]) - 1] + " - Moon " + str(moonCall["Data"]["orbitIndex"])
                )
                moonSlug = self.romanNumerals[int(moonCall["Data"]["celestialIndex"]) - 1] + "-Moon-" + str(moonCall["Data"]["orbitIndex"])

            else:
                
                locationData["Moon"] = locationData["System"] + " Unknown Planet Moon Unknown"
                moonSlug = "N-Moon-0"

            return "{Moon} [{Region}]".format(
                Moon=self.makeLink(
                    link="https://evemaps.dotlan.net/system/{system}/{slug}".format(
                        system=locationData["System"].replace(" ", "_"),
                        slug=moonSlug
                    ),
                    text=locationData["Moon"]
                ),
                Region=self.makeLink(
                    link="https://evemaps.dotlan.net/map/{region}/{system}".format(
                        region=locationData["Region"].replace(" ", "_"),
                        system=locationData["System"].replace(" ", "_")
                    ),
                    text=locationData["Region"]
                )
            )

        elif planetID is not None:

            planetCall = self.SDEHandler.call(table="mapPlanets", record=int(planetID), retries=1)

            if planetCall["Success"]:

                locationData["Planet"] = (
                    planetCall["Data"]["uniqueName"][self.language] 
                    if "uniqueName" in planetCall["Data"] 
                    else locationData["System"] + " " + self.romanNumerals[int(planetCall["Data"]["celestialIndex"]) - 1]
                )
                planetSlug = self.romanNumerals[int(planetCall["Data"]["celestialIndex"]) - 1]

            else:

                locationData["Planet"] = locationData["System"] + " Unknown Planet"
                planetSlug = "N"

            return "{Planet} [{Region}]".format(
                Planet=self.makeLink(
                    link="https://evemaps.dotlan.net/system/{system}/{slug}".format(
                        system=locationData["System"].replace(" ", "_"),
                        slug=planetSlug
                    ),
                    text=locationData["Planet"]
                ),
                Region=self.makeLink(
                    link="https://evemaps.dotlan.net/map/{region}/{system}".format(
                        region=locationData["Region"].replace(" ", "_"),
                        system=locationData["System"].replace(" ", "_")
                    ),
                    text=locationData["Region"]
                )
            )

        else:

            return "{System} [{Region}]".format(
                System=self.makeLink(
                    link="https://evemaps.dotlan.net/system/{system}".format(
                        system=locationData["System"].replace(" ", "_")
                    ),
                    text=locationData["System"]
                ),
                Region=self.makeLink(
                    link="https://evemaps.dotlan.net/map/{region}/{system}".format(
                        region=locationData["Region"].replace(" ", "_"),
                        system=locationData["System"].replace(" ", "_")
                    ),
                    text=locationData["Region"]
                )
            )

    def getADM(self, systemID):

        sovCall = self.ESIHandler.call(method="GET", endpoint="/sovereignty/systems", retries=1)

        if sovCall["Success"]:

            for eachStructure in sovCall["Data"]["solar_systems"]:

                if int(systemID) == int(eachStructure["solar_system_id"]) and "alliance" in eachStructure["claim"]:

                    return eachStructure["claim"]["alliance"]["development"]["activity_defense_multiplier"]

        return 0

    def getStructure(self, structureID, structureTypeID, systemID, fallBackName = None):

        #Sovereignty Structures
        if int(structureTypeID) in [32458, 32226]:

            systemCall = self.SDEHandler.call(table="mapSolarSystems", record=int(systemID), retries=1)

            if systemCall["Success"]:

                systemName = systemCall["Data"]["name"][self.language]

            else:

                systemName = "Unknown System {id}".format(id=systemID)

            typeCall = self.SDEHandler.call(table="types", record=int(structureTypeID), retries=1)

            if typeCall["Success"]:

                typeName = typeCall["Data"]["name"][self.language]

            else:

                typeName = "Unknown Type {id}".format(id=structureTypeID)

            return systemName + " " + typeName

        #Customs Offices / Gantries
        elif int(structureTypeID) in [2233, 3962]:

            return fallBackName
        
        #Skyhooks
        elif int(structureTypeID) == 81080:

            return "An Orbital Skyhook"

        #Upwell Structures
        else:

            typeCall = self.SDEHandler.call(table="types", record=int(structureTypeID), retries=1)

            if typeCall["Success"]:

                typeName = typeCall["Data"]["name"][self.language]

            else:

                typeName = "Unknown Type {id}".format(id=structureTypeID)

            structureCall = self.ESIHandler.call(method="GET", endpoint="/universe/structures/{structure_id}", structure_id=int(structureID), retries=1)

            if structureCall["Success"]:

                structureName = structureCall["Data"]["name"]
                self.verified_owner = structureCall["Data"]["owner_id"]

            else:

                structureName = "Unknown Structure {id}".format(id=structureID)

            return "{name} ({type})".format(
                name=structureName,
                type=typeName
            )

    def getCorpLink(self, corpData):

        if corpData["Alliance ID"] is not None:

            return "{Corp} [{Alliance}]".format(
                Corp=self.makeLink(
                    link="https://zkillboard.com/corporation/{id}/".format(id=corpData["Corporation ID"]),
                    text=corpData["Corporation"]
                ),
                Alliance=self.makeLink(
                    link="https://evemaps.dotlan.net/alliance/{id}".format(id=corpData["Alliance ID"]),
                    text=corpData["Alliance"]
                )
            )

        else:

            return "{Corp}".format(
                Corp=self.makeLink(
                    link="https://zkillboard.com/corporation/{id}/".format(id=corpData["Corporation ID"]),
                    text=corpData["Corporation"]
                )
            )

    def getCharacterLink(self, playerData):

        if playerData["Alliance ID"] is not None:

            return "{Character} ({Corp}) [{Alliance}]".format(
                Character=self.makeLink(
                    link="https://zkillboard.com/character/{id}/".format(id=playerData["ID"]),
                    text=playerData["Name"]
                ),
                Corp=self.makeLink(
                    link="https://evemaps.dotlan.net/corp/{id}".format(id=playerData["Corporation ID"]),
                    text=playerData["Corporation"]
                ),
                Alliance=self.makeLink(
                    link="https://evemaps.dotlan.net/alliance/{id}".format(id=playerData["Alliance ID"]),
                    text=playerData["Alliance"]
                )
            )

        else:

            return "{Character} ({Corp})".format(
                Character=self.makeLink(
                    link="https://zkillboard.com/character/{id}/".format(id=playerData["ID"]),
                    text=playerData["Name"]
                ),
                Corp=self.makeLink(
                    link="https://evemaps.dotlan.net/corp/{id}".format(id=playerData["Corporation ID"]),
                    text=playerData["Corporation"]
                )
            )

    def getEntityLink(self, entityID):

        if entityID is None or int(entityID) == 0:

            return "Unknown Character"

        #NPC Corporation Entities
        elif 1000000 <= int(entityID) <= 2000000:

            corpData = self.getCorporationAffiliation(entityID)
            return self.getCorpLink(corpData)

        #Players
        else:

            playerData = self.getCharacterAffiliation(entityID)
            return self.getCharacterLink(playerData)

    def makeLink(self, link, text):

        if self.platform == "Slack":

            return "<{link}|{text}>".format(link=link, text=text)

        elif self.platform == "Discord":

            return "[{text}]({link})".format(text=text, link=link)

        else:

            return ""

    def parseTimestamp(self, timestamp):

        #Eve notifications use both LDAP and Unix timestamps, we need to be able to work with both.
        if len(str(timestamp)) >= 17:

            unixTime = int((int(timestamp) / 10000000) - 11644473600)

        else:

            unixTime = int(timestamp)

        return datetime.fromtimestamp(unixTime, UTC).strftime("%d %B, %Y - %H:%M:%S EVE")
