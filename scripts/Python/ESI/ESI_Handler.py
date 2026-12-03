from enum import Enum
from urllib.parse import urlencode

from ESI import ESI_Base

class CacheMethod(Enum):
    NONE = "None"
    TTL = "TTL"
    DAILY = "Daily"

class Handler(ESI_Base.Base):

    esiURL = "https://esi.evetech.net"

    def __init__(
        self, 
        databaseConnection, 
        versionVariables, 
        accessToken = None,
        alwaysPassAccessToken = False,
        compatibilityDate = None
    ):
    
        self.databaseConnection = databaseConnection
        
        self.accessToken = accessToken

        self.alwaysPassAccessToken = alwaysPassAccessToken
        self.compatibilityDate = compatibilityDate if compatibilityDate is not None else self.compatibilityDate
        
        self.buildUserAgent(versionVariables)

        self.methodList = {}
        self.buildSpec()

    def buildUserAgent(self, versionVariables):

        if versionVariables.app_name and versionVariables.app_name.strip():

            self.userAgent = "{app_name}/{app_version} ({contact_info}; +{app_github}) Project-Overhaul/{overhaul_version} (+{overhaul_github})".format(
                app_name = versionVariables.app_name,
                app_version = versionVariables.app_version,
                contact_info = versionVariables.client_contact_info,
                app_github = versionVariables.app_github,
                overhaul_version = versionVariables.overhaul_version,
                overhaul_github = versionVariables.overhaul_github
            )

        else:

            self.userAgent = "Project-Overhaul/{overhaul_version} ({contact_info}; +{overhaul_github})".format(
                overhaul_version = versionVariables.overhaul_version,
                contact_info = versionVariables.client_contact_info,
                overhaul_github = versionVariables.overhaul_github
            )

    def buildSpec(self):

        openAPIRequest = self.makeRequest(
            method = "GET",
            endpoint = "/meta/openapi.json",
            url = self.esiURL + "/meta/openapi.json",
            payload = None,
            accessToken = None,
            statusCodes = {200: {"Code": 200, "Expect Content": True}},
            cacheMethod = "Daily",
            cacheTTL = None,
            retries = 1
        )

        if openAPIRequest["Success"]:

            for endpoint, endpointMethods in openAPIRequest["Data"]["paths"].items():

                for method, methodDetails in endpointMethods.items():

                    arguments = {}
                    requiredArguments = []
                    statusCodes = {}

                    # Defined parameters
                    if "parameters" in methodDetails:

                        for parameter in methodDetails["parameters"]:

                            # Ignore parameters that are references to other definitions in the OpenAPI spec, we'll handle these manually
                            if "$ref" not in parameter:

                                arguments[parameter["name"]] = {
                                    "Name": parameter["name"],
                                    "In": parameter["in"],
                                    "Is Array": (
                                        "schema" in parameter and "type" in parameter["schema"] and parameter["schema"]["type"] == "array"
                                    ),
                                    "Required": parameter["required"] if "required" in parameter else False
                                }

                                if arguments[parameter["name"]]["Required"]:
                                    requiredArguments.append(parameter["name"])

                    # Request body (if applicable)
                    if "requestBody" in methodDetails:

                        arguments["body"] = {
                            "Name": "body",
                            "In": "request_body",
                            "Required": methodDetails["requestBody"]["required"] if "required" in methodDetails["requestBody"] else False
                        }

                        if arguments["body"]["Required"]:
                            requiredArguments.append("body")

                    # Success codes
                    for responseCode, responseDetails in methodDetails["responses"].items():

                        typedStatusCode = int(responseCode) if responseCode.isdigit() else responseCode

                        statusCodes[typedStatusCode] = {
                            "Code": typedStatusCode,
                            "Expect Content": ("content" in responseDetails)
                        }

                    # Spec-Defined Caching Behavior
                    if "x-client-cache-ttl" in methodDetails:
                        cacheMethod = CacheMethod.TTL
                        cacheTTL = methodDetails["x-client-cache-ttl"]
                    elif "This route expires daily" in methodDetails["description"]:
                        cacheMethod = CacheMethod.DAILY
                        cacheTTL = None
                    else:
                        cacheMethod = CacheMethod.NONE
                        cacheTTL = None

                    # Manually defining cache behavior for certain endpoints that don't have it defined in the OpenAPI spec
                    if (
                        endpoint in [
                            "/universe/names", 
                            "/universe/ids",
                            "/characters/{character_id}/assets/locations",
                            "/characters/{character_id}/assets/names",
                            "/corporations/{corporation_id}/assets/locations",
                            "/corporations/{corporation_id}/assets/names",
                            "/route/{origin_system_id}/{destination_system_id}"
                        ] 
                        and cacheMethod == CacheMethod.NONE
                    ):
                        cacheMethod = CacheMethod.TTL
                        cacheTTL = 3600

                    self.register(
                        requestMethod = method.upper(),
                        endpoint = endpoint,
                        arguments = arguments,
                        requiredArguments = requiredArguments,
                        authenticated = ("security" in methodDetails),
                        statusCodes = statusCodes,
                        cacheMethod = cacheMethod,
                        cacheTTL = cacheTTL
                    )
        else:

            raise Exception("Failed to retrieve the ESI OpenAPI specification.")

    def register(
        self, 
        requestMethod: str, 
        endpoint: str, 
        arguments: dict, 
        requiredArguments: list,
        authenticated: bool,
        statusCodes: dict,
        cacheMethod: CacheMethod,
        cacheTTL: int | None
    ):

        if requestMethod not in self.methodList:
            self.methodList[requestMethod] = {}

        self.methodList[requestMethod][endpoint] = {
            "Method": requestMethod,
            "Endpoint": endpoint,
            "Required Arguments": requiredArguments,
            "Arguments": arguments,
            "Authenticated": authenticated,
            "Status Codes": statusCodes,
            "Cache Method": cacheMethod.value,
            "Cache TTL": cacheTTL
        }

    def updateAccessToken(self, accessToken):

        self.accessToken = accessToken

    def call(self, method: str, endpoint: str, **arguments):
        """Makes an ESI Request

        Args:
            method: The HTTP method to use
            endpoint: The ESI endpoint to use, define by the ESI specification
            **arguments: 
                Arguments should be named according to the ESI specification. <br>
                Arguments not in the ESI specification or defined here will not be used. <br>
                Lists should be passed for array-type arguments. <br>
                Request bodies should be passed to the 'body' argument as Lists or Dictionaries. <br>
                'retries' can be passed to specify the integer number of retries to attempt in the event of an error. <br>
        Returns:
            A Dictionary: {"Success": bool, "Data": (dict | list | None), "Status Code": int, "Headers": dict}
        """
        method = method.upper()
    
        if (
            method in self.methodList and 
            endpoint in self.methodList[method]
        ):

            endpointData = self.methodList[method][endpoint]

            missingRequirements = [x for x in endpointData["Required Arguments"] if x not in arguments]
            
            if (not missingRequirements):
            
                url = self.esiURL + endpoint
                pathParameters = {}
                queryParameters = {}

                for argumentName, argumentValue in arguments.items():

                    if argumentName in endpointData["Arguments"]:

                        argumentDetails = endpointData["Arguments"][argumentName]

                        if argumentDetails["In"] == "path":
                            pathParameters[argumentName] = argumentValue
                        elif argumentDetails["In"] == "query":
                            queryParameters[argumentName] = ",".join(argumentValue) if isinstance(argumentValue, list) else argumentValue

                if pathParameters:
                    url = url.format(**pathParameters)
                if queryParameters:
                    url = (url + "?" + urlencode(queryParameters))

                return self.makeRequest(
                    method = method,
                    endpoint = endpoint,
                    url = url,
                    payload = (arguments["body"] if "body" in arguments else None),
                    accessToken = (self.accessToken if (endpointData["Authenticated"] or self.alwaysPassAccessToken) else None),
                    statusCodes = endpointData["Status Codes"],
                    cacheMethod = endpointData["Cache Method"],
                    cacheTTL = endpointData["Cache TTL"],
                    retries = (arguments["retries"] if "retries" in arguments else 0)
                )
                
            else:
            
                raise TypeError("Missing the required [" + ", ".join(missingRequirements) + "] argument(s) for the " + endpoint + " " + method + " endpoint.")
            
        else:
        
            raise NameError("The requested " + endpoint + " " + method + " endpoint is not registered.")
    