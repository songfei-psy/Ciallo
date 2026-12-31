import AppKit
import Security
import LocalAuthentication

let noticeRule = "不得在会议室、实验室内组织、开展违反国家法律法规以及违反党和国家意识形态规定的各类活动"
enum PersonalProfile {
    static let query:Dict = [
        kSecClass as String:kSecClassGenericPassword,
        kSecAttrService as String:"org.ccnn.meeting.room",
        kSecAttrAccount as String:"local-contact",
        kSecAttrSynchronizable as String:false
    ]
    static func item(_ video:Bool)->Dict {
        var q=query
        if video {q[kSecAttrService as String]="org.ccnn.meeting.video.pku"}
        return q
    }
    static func write(_ data:Dict,video:Bool=false) -> Bool {
        let query=item(video)
        guard let blob=try? JSONSerialization.data(withJSONObject:data) else {return false}
        let value=[kSecValueData as String:blob]
        let result=SecItemUpdate(query as CFDictionary,value as CFDictionary)
        if result==errSecItemNotFound {
            var item=query
            item[kSecValueData as String]=blob
            item[kSecAttrLabel as String]=video ? "Ciallo 北大视频申请":"Ciallo 会议室联系人"
            item[kSecAttrAccessible as String]=kSecAttrAccessibleWhenUnlockedThisDeviceOnly
            return SecItemAdd(item as CFDictionary,nil)==errSecSuccess
        }
        return result==errSecSuccess
    }
    static func read(interactive:Bool=true,video:Bool=false) -> Dict? {
        var q=item(video)
        q[kSecReturnData as String]=true
        if !interactive {
            let context=LAContext()
            context.interactionNotAllowed=true
            q[kSecUseAuthenticationContext as String]=context
        }
        var result:CFTypeRef?
        guard SecItemCopyMatching(q as CFDictionary,&result)==errSecSuccess,let data=result as? Data else {return nil}
        return (try? JSONSerialization.jsonObject(with:data)) as? Dict
    }
}
