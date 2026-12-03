import hashlib
import json
import base64
import time
import requests
import email

class Base:

    compatibilityDate = "2026-11-30"

    def hashRequest(self, url, method, payload, accessToken):
    
        hashingDict = {
            "URL": url, 
            "Method": method, 
            "Payload": payload, 
            "Subject": self.unpackAccessToken(accessToken)["Payload"]["sub"] if accessToken is not None else None
        }
        
        hashingData = str.encode(
            json.dumps(hashingDict, separators=(",", ":"))
        )
        
        return hashlib.sha256(hashingData).hexdigest()
        
    def unpackAccessToken(self, accessToken):
        
        if accessToken is not None:

            accessArray = accessToken.split(".")
            accessHeader = json.loads(base64.b64decode(accessArray[0] + "===").decode("utf-8"))
            accessPayload = json.loads(base64.b64decode(accessArray[1] + "===").decode("utf-8"))
            accessSignature = accessArray[2]

            return {
                "Token": accessToken,
                "Header": accessHeader,
                "Payload": accessPayload,
                "Signature": accessSignature
            }

        else:

            return {
                "Token": None,
                "Header": None,
                "Payload": None,
                "Signature": None
            }

    def cleanupCache(self):
    
        databaseCursor = self.databaseConnection.cursor(buffered=True)
    
        cleanupStatement = "DELETE FROM esicache WHERE expiration <= %s"
        currentTime = int(time.time())
        
        databaseCursor.execute(cleanupStatement, (currentTime,))
        
        self.databaseConnection.commit()
        databaseCursor.close()
        
    def checkCache(self, endpoint, hash):
    
        databaseCursor = self.databaseConnection.cursor(buffered=True)
    
        checkStatement = "SELECT response FROM esicache WHERE endpoint=%s AND hash=%s AND expiration > %s"
        currentTime = int(time.time())
        
        databaseCursor.execute(checkStatement, (endpoint, hash, currentTime))
        
        result = False
        
        for (response, ) in databaseCursor:
        
            result = json.loads(response)
        
        databaseCursor.close()
        
        return result
        
    def populateCache(self, endpoint, hash, response, expires):

        response_to_save = json.dumps(response, separators=(",", ":"))
    
        databaseCursor = self.databaseConnection.cursor(buffered=True)
    
        insertStatement = "INSERT INTO esicache (endpoint, hash, expiration, response) VALUES (%s, %s, %s, %s)"
        
        databaseCursor.execute(insertStatement, (endpoint, hash, expires, response_to_save))
        
        self.databaseConnection.commit()
        databaseCursor.close()

    def determineCacheExpiry(self, responseHeaders: dict, cacheMethod: str, cacheTTL: int | None):

        # Prioritize the Cache-Control header if it exists
        if "Cache-Control" in responseHeaders:

            rawCacheDirectives = responseHeaders["Cache-Control"].split(", ")
            cacheDirectives = {}

            for eachDirective in rawCacheDirectives:

                if "=" in eachDirective:

                    directiveParts = eachDirective.split("=", 1)
                    cacheDirectives[directiveParts[0]] = directiveParts[1]

                else:

                    cacheDirectives[eachDirective] = None

            if not set(["no-store", "no-cache"]).isdisjoint(cacheDirectives.keys()):

                return 0

            if "Date" in responseHeaders and "max-age" in cacheDirectives:

                parsedDate = email.utils.parsedate_to_datetime(responseHeaders["Date"])
                referenceTimestamp = int(parsedDate.timestamp())
                return referenceTimestamp + int(cacheDirectives["max-age"])

        # Fallback to the Expires header if it exists
        if "Expires" in responseHeaders:

            parsedExpires = email.utils.parsedate_to_datetime(responseHeaders["Expires"])
            return int(parsedExpires.timestamp())

        # Finally fallback to our spec-defined cache methods
        if cacheMethod == "None":
            return 0
        elif cacheMethod == "Daily":
            return int(time.time()) + ((86400 + 43200 - (int(time.time()) % 86400)) % 86400)   # 12:00 UTC the next day
        elif cacheMethod == "TTL":
            return int(time.time()) + cacheTTL
        else:
            return 0

        
    def makeRequest(
        self, 
        method: str, 
        endpoint: str, 
        url: str, 
        payload: dict | list | None, 
        accessToken: str | None, 
        statusCodes: dict, 
        cacheMethod: str,
        cacheTTL: int | None, 
        retries: int = 0
    ):
    
        responseData = {"Success": False, "Data": [], "Status Code": None, "Headers": None}
    
        self.cleanupCache()
        
        cacheCheck = self.checkCache(
            endpoint,
            self.hashRequest(url, method, payload, accessToken)
        )
        
        if cacheCheck != False:
        
            responseData = cacheCheck
            
            return responseData
            
        else:
        
            for retryCounter in range(retries + 1):
            
                requestMethod = getattr(requests, method.lower())
                
                headers = {
                    "accept": "application/json",
                    "X-Compatibility-Date": self.compatibilityDate,
                    "X-User-Agent": self.userAgent
                }
                
                if accessToken is not None:
                
                    headers["Authorization"] = "Bearer " + accessToken
                    
                if payload is not None:
                
                    requestData = json.dumps(payload)
                    headers["Content-Type"] = "application/json"
                    
                else:
                
                    requestData = None
                
                request = requestMethod(
                    url = url, 
                    data = requestData, 
                    headers = headers
                )

                responseData["Status Code"] = request.status_code
                responseData["Headers"] = dict(request.headers)
                
                if request.status_code in statusCodes:
                
                    responseData["Success"] = True
                    
                    if statusCodes[request.status_code]["Expect Content"]:
                    
                        try:
                            responseData["Data"] = json.loads(request.text)
                        except:
                            pass

                        cacheExpiry = self.determineCacheExpiry(responseData["Headers"], cacheMethod, cacheTTL)

                        if cacheExpiry > 0:

                            self.populateCache(
                                endpoint, 
                                self.hashRequest(url, method, payload, accessToken), 
                                responseData, 
                                cacheExpiry
                            )
                        
                    return responseData
                    
                elif retryCounter == retries:
                
                    responseData["Success"] = False
                    
                    if statusCodes["default"]["Expect Content"]:
                    
                        try:
                        
                            responseData["Data"] = json.loads(request.text)
                        
                        except:
                        
                            pass
                        
                    return responseData
            