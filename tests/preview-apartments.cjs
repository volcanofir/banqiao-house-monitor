// Run with node tests/preview-apartments.cjs
const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const files={'door-areas-v2.json':[
 ['光復街1號3樓',25.7,22.5,1,2.2,'三層','五層'],
 ['光復街2號3樓',25.7,23.5,0,2.2,'三層','五層'],
 ['光復街3號2樓',25.7,22.5,1,2.2,'二層','五層'],
 ['光復街3號4樓',25.7,22.5,1,2.2,'四層','五層'],
 ['光復街4號1樓',20,20,0,0,'一層，騎樓','五層'],
 ['光復街5號3樓',21,20,1,0,'三層','五層'],
 ['光復街6號3樓',21,20,1,0,'三層','五層']
], 'rakuya-seven-roads.json':{listings:[{listingId:1,mainArea:22.5,areaBuilding:25.7}]},
 'houseprice-seven-roads.json':{listings:[{listingId:2,attachedArea:3.2,areaBuilding:25.7}]}};
const context={window:{},document:{addEventListener(){}},fetch:async k=>({ok:true,json:async()=>files[k]})};
vm.runInNewContext(fs.readFileSync('docs/preview/door-lookup.js','utf8'),context);
const check=patch=>context.window.bqmDoorCenter.compare({title:'公寓',road:'板橋區光復街',floor:'3/5樓',size:25.7,mainArea:22.5,attachedArea:3.2,...patch});
(async()=>{
 const one=await check({});assert.equal(one.hits.length,1);assert.equal(one.hits[0].rank,'高度符合');
 assert.equal(one.hits[0].addr,'光復街1號3樓');
 assert.equal((await check({size:25.71,mainArea:22.51,attachedArea:3.19})).hits.length,1);
 for(const v of [{size:25.72},{mainArea:22.52},{attachedArea:3.22},{attachedArea:1},{floor:'1/5樓'},{floor:'3/4樓'},{address:'光復街居仁巷1號'}])assert.equal((await check(v)).hits.length,0);
 for(const v of [{mainArea:null},{attachedArea:null},{attachedArea:''},{floor:'2~3/5樓'},{sourceListings:[{mainArea:22.53}]}])assert.ok((await check(v)).insufficient);
 assert.equal((await check({size:20,mainArea:20,attachedArea:0,floor:'1/5樓'})).hits.length,1);
 const many=await check({size:21,mainArea:20,attachedArea:1});assert.equal(many.hits.length,2);assert.ok(many.hits.every(x=>x.rank==='可能符合'));
 assert.equal((await check({mainArea:null,attachedArea:null,sourceListings:[{id:'樂屋:1'},{id:'5168:2'}]})).hits.length,1);
 console.log('Preview apartment regression checks passed');
})().catch(e=>{console.error(e);process.exitCode=1});
