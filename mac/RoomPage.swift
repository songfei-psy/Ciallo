import SwiftUI

// Store names only. The portal resolves the current calendar on every connection.
extension Model {
    static func validRoom(_ n:String)->Bool {
        n.range(of:#"\A[0-9]{3,5}[A-Z]?(?:-[0-9A-Z]{1,3})?\z"#,options:.regularExpression) != nil
    }
    var roomOptions:[String] {
        let options=roomChoices+extraRooms+[defaultRoom,monthly.roomNumber,plan.roomNumber,legacyRoom]
        return Array(Set(options.filter(Self.validRoom))).sorted{$0.localizedStandardCompare($1) == .orderedAscending}
    }
    func savePreferredRoom(_ n:String) {
        preferredRoom=n
        defaults.set(n,forKey:"preferredRoom")
    }
    func selectRoom(_ n:String,monthly temporary:Bool) {
        guard !busy,Self.validRoom(n) else {message("请输入有效的会议室号，例如 1701。",true);return}
        if !temporary {
            savePreferredRoom(n)
            plan.roomNumber=n
            reviewedPlan=nil;auth=[:]
            if manualTerm==nil && current.isEmpty && !sample {
                manual=[:];editing=false;local["room"]=nil;place=effective.place
            }
        }
        if monthly.roomNumber != n {
            monthly.roomNumber=n
            reviews["room"]=nil;expanded="";manualPlatform="";agree=false
            monthNeedsLoad=true
        }
        if page == .month && monthNeedsLoad {
            loadLocalRoom()
            return
        }
        if temporary {
            message("本月查看 "+n+"，请重新核对北大。默认会议室和后台计划不变。")
        } else {
            message("已设为默认会议室 "+n+"。"+(enabled ? "后台更换房间需在学期计划中重新确认。":""))
        }
    }
    func loadLocalRoom(){
        let request=monthly.request("room","plan",month)
        monthNeedsLoad=false
        task("读取该会议室本机记录…",work:{execute(request)}){result in
            self.reviews["room"]=Review(rows:result.items("rows"),problem:result.s("error"))
            self.message("本月查看 "+self.monthly.roomNumber+"，已切换本机记录，请重新核对北大。")
        }
    }
    func restoreTerm(){
        var t=Term(config.items("terms").last ?? [:],hour:activeHour,enabled:enabled)
        t.videoProvider=defaultVideo
        selectRoom(t.roomNumber,monthly:false)
        plan=t
        message("已还原学期设置和会议室，腾讯会议账号保持当前选择。")
    }
    func refreshRooms(){
        task("正在读取北大会议室列表，不提交预约…",work:{execute(["operation":"room_list"])}) {r in
            let items=r.list("rooms").filter(Self.validRoom)
            if items.isEmpty {
                let msg=r.s("error","未读取到会议室，保留本机列表。")
                if msg.contains("登录"){self.setSession("room","login")}
                self.message(msg,true);return
            }
            self.roomChoices=items
            self.classrooms=r.list("classrooms").filter{items.contains($0)}
            defaults.set(self.classrooms,forKey:"campusClassrooms")
            defaults.set(items,forKey:"campusRoomChoices")
            self.setSession("room","checked")
            self.message("已读取 "+String(items.count)+" 个可选房间，当前选择不变。")
        }
    }
}
struct RoomPicker:View {
    @ObservedObject var m:Model
    let monthly:Bool
    var body:some View{
        let binding=Binding<String>(get:{monthly ? m.monthly.roomNumber:m.defaultRoom},
            set:{m.selectRoom($0,monthly:monthly)})
        return Picker(monthly ? "本月会议室":"默认会议室",selection:binding){
            ForEach(m.roomOptions,id:\.self){n in
                Text(n+(m.classrooms.contains(n) ? " 教室":"")).tag(n)
            }
        }.labelsHidden().controlSize(.large).frame(width:126)
    }
}
struct RoomField:View {
    @ObservedObject var m:Model
    let monthly:Bool
    @State var adding=false
    @State var entered=""
    func addNumber(){
        let n=entered.trimmingCharacters(in:.whitespacesAndNewlines).uppercased()
        guard Model.validRoom(n) else {
            m.message("请输入会议室号，例如 1701，无需填写楼名。",true);return
        }
        if !m.roomOptions.contains(n) {
            m.extraRooms.append(n)
            defaults.set(m.extraRooms,forKey:"extraRoomChoices")
        }
        m.selectRoom(n,monthly:monthly)
        entered="";adding=false
    }
    var body:some View{
        VStack(alignment:.leading,spacing:9){
            HStack(spacing:12){
                Text(monthly ? "本月会议室":"默认会议室").type(13,sub).frame(width:90,alignment:.leading)
                Text("王克桢楼").type(14)
                RoomPicker(m:m,monthly:monthly)
                Act("刷新列表","arrow.clockwise",.link){m.refreshRooms()}
                Act(adding ? "取消":"添加房间号","",.link){entered="";adding.toggle()}
                Spacer(minLength:0)
            }
            if adding {
                HStack {
                    TextField("例如 1701",text:$entered).entry().frame(width:135).onSubmit{addNumber()}
                    Act("添加并选择","",.small){addNumber()}.disabled(entered.isEmpty)
                    Caption("预约时会再次核对校内日历。")
                }
            }
            if monthly {Caption("仅用于本月查询和手动预约，后台计划不变。")}
            else if !m.roomChoices.isEmpty && !m.roomChoices.contains(m.defaultRoom){
                Caption("上次校内列表未包含此房间。核对和预约时找不到对应日历会自动停止。")
            }
            else if m.enabled && m.defaultRoom != Term(m.config.items("terms").last ?? [:]).roomNumber {
                Caption("月度预约使用 "+m.defaultRoom+"。后台仍使用 "+Term(m.config.items("terms").last ?? [:]).roomNumber+"，请在学期计划中确认更换。")
            } else {
                Caption(m.roomChoices.isEmpty ? "月度预约默认使用此房间。登录北大后可刷新列表，也可手动添加。":"月度预约默认使用此房间。临时换房可在月度预约中选择。")
            }
        }
    }
}
