#include "flowreviewreceipt.h"
#include <cstdio>
#define CHECK(test) do { if (!(test)) { std::fprintf(stderr,"line %d: %s\n",__LINE__,#test); return 1; }} while(false)
int main()
{
    const QString token(64, u'c');
    const QJsonObject first{{"id","notes"},{"kind","tool"}}, second{{"id","audio"},{"kind","tool"}};
    const QJsonObject graph{{"nodes",QJsonArray{first,second}},{"version",1}};
    const QJsonArray files{"a.txt","b.txt"};
    const QJsonObject request{{"workflow",graph},{"inputs",files}};
    const QJsonObject issue{{"code","engine_idle"},{"blocking",false}};
    const QJsonObject idle{{"id","audio"},{"kind","tool"},{"incoming",0},{"issues",QJsonArray{issue}}};
    const QJsonObject live{{"id","notes"},{"kind","tool"},{"incoming",2},{"issues",QJsonArray{}}};
    const QJsonObject valid{{"inputs",2},{"summary",QJsonObject{{"routed",2}}},{"snapshot",token},{"nodes",QJsonArray{idle,live}}};
    FlowReviewReceipt receipt;
    const auto result = [&](QJsonObject data) { receipt.observe(request,data); return receipt.take(graph,files,token); };
    const auto rows = [&](QJsonObject a,QJsonObject b){ auto data=valid; data["nodes"]=QJsonArray{a,b}; return result(data); };
    CHECK(!receipt.take(graph,files,token));
    CHECK(result(valid) == QStringList{"audio"});
    CHECK(!receipt.take(graph,files,token)); // consumes even on success
    receipt.observe(request,valid); CHECK(!receipt.take(graph,QJsonArray{"b.txt","a.txt"},token));
    CHECK(!receipt.take(graph,files,token));
    receipt.observe(request,valid); CHECK(!receipt.take({},files,token));
    receipt.observe(request,valid); CHECK(!receipt.take(graph,files,QString(64,u'b')));
    receipt.observe(request,valid); receipt.clear(); CHECK(!receipt.take(graph,files,token));
    auto changed = idle; changed["incoming"]=1; CHECK(!rows(changed,live));
    changed=idle; changed["issues"]=QJsonArray{QJsonObject{{"code","engine"},{"blocking",true}}}; CHECK(!rows(changed,live));
    changed=idle; changed["issues"]=QJsonArray{QJsonObject{{"code","engine_idle"}}}; CHECK(!rows(changed,live));
    changed=idle; changed["kind"]="filter"; CHECK(!rows(changed,live));
    CHECK(!rows(idle,idle));
    changed=idle; changed["issues"]=QJsonArray{}; CHECK(rows(changed,live)==QStringList{});
    auto data=valid; data["summary"]=QJsonObject{{"no_tool_route",2}}; CHECK(!result(data));
    data=valid; data["inputs"]=0; CHECK(!result(data));
    data=valid; data["nodes"]=QJsonArray{idle}; CHECK(!result(data));
    changed=idle; changed["id"]="foreign"; CHECK(!rows(changed,live));
    return 0;
}
