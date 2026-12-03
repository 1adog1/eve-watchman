import time
import json
from base64 import standard_b64encode
import requests

class Base:

    successCodes = [200]

    def cleanupCache(self):
    
        databaseCursor = self.databaseConnection.cursor(buffered=True)
    
        cleanupStatement = """
            DELETE FROM 
                sdecache 
            WHERE 
                expiration <= %s
                OR (
                    sde_release != 'latest'
                    AND sde_release != %s
                )
        """
        currentTime = int(time.time())
        
        databaseCursor.execute(cleanupStatement, (currentTime, self.specRelease))
        
        self.databaseConnection.commit()
        databaseCursor.close()
        
    def checkCache(self, path: str, release: str):
    
        databaseCursor = self.databaseConnection.cursor(buffered=True)
    
        checkStatement = "SELECT response FROM sdecache WHERE path=%s AND sde_release=%s AND expiration > %s"
        currentTime = int(time.time())
        
        databaseCursor.execute(checkStatement, (path, release, currentTime))
        
        result = False
        
        for (response, ) in databaseCursor:
        
            result = json.loads(response)
        
        databaseCursor.close()
        
        return result
        
    def populateCache(self, path: str, release: str, response: dict, expires: int):

        response_to_save = json.dumps(response, separators=(",", ":"))
    
        databaseCursor = self.databaseConnection.cursor(buffered=True)
    
        insertStatement = "REPLACE INTO sdecache (path, sde_release, expiration, response) VALUES (%s, %s, %s, %s)"
        
        databaseCursor.execute(insertStatement, (path, release, expires, response_to_save))
        
        self.databaseConnection.commit()
        databaseCursor.close()

    def makeRequest(self, path: str, release: str, expiration: int, retries: int):

        responseData = {"Success": False, "Data Type": None, "Data": [], "Status Code": None, "Headers": None}

        if self.specRelease is not None:
            self.cleanupCache()

        cacheCheck = self.checkCache(path, release)

        if cacheCheck != False:
        
            responseData = cacheCheck
            
            return responseData

        else:

            for retryCounter in range(retries + 1):

                url = self.sdeURL + release + path

                headers = {
                    "accept": "application/json",
                    "X-User-Agent": self.userAgent
                }

                request = requests.get(url, headers=headers)

                responseData["Status Code"] = request.status_code
                responseData["Headers"] = dict(request.headers)
                
                if request.status_code in self.successCodes:

                    responseData["Success"] = True

                    # Standard JSON - We just need to parse it
                    if path.endswith(".json") or path.endswith("/"):

                        try:
                            responseData["Data"] = json.loads(request.text)
                        except:
                            pass

                        responseData["Data Type"] = "JSON"

                    # JSONL - We need to parse it line-by-line
                    elif path.endswith(".jsonl"):

                        responseData["Data"] = []

                        for eachLine in request.text.split("\n"):

                            try:
                                responseData["Data"].append(json.loads(eachLine))
                            except:
                                pass

                        responseData["Data Type"] = "JSON"

                    # Simple string - Dump it
                    elif (
                        "Content-Type" in responseData["Headers"] 
                        and responseData["Headers"]["Content-Type"].startswith("text/plain")
                    ):
                        
                        responseData["Data"] = request.text
                        responseData["Data Type"] = "String"

                    # Binary data - Dump it as Base64
                    else:

                        responseData["Data"] = standard_b64encode(request.content).decode("UTF-8")
                        responseData["Data Type"] = "Base64-Encoded Binary"

                    if self.cacheResponses:
                        self.populateCache(
                            path,
                            release,
                            responseData,
                            expiration
                        )

                    return responseData

                elif retryCounter == retries:
                    
                    try:
                    
                        responseData["Data"] = json.loads(request.text)
                        responseData["Data Type"] = "JSON"
                    
                    except:
                    
                        pass
                        
                    return responseData